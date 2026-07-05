# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A CLI tool (`playola`) that turns an article listing albums into an importable
playlist. Claude extracts the artist/album list from the article text, each album is
resolved to its real tracks against a streaming service, and the result is written as a
CSV + M3U (`.m3u8`). With an Apple Developer account configured, it can also **push the
playlist directly into the user's Apple Music library** (`--push`, or the `push`
subcommand on an existing file) instead of routing through a converter.

## Commands

Packaged as a `uv` project — uv manages the environment on first run, so there is no
`.venv` to create by hand. Set the Claude key:

```sh
export ANTHROPIC_API_KEY=sk-ant-...        # or an `ant auth login` profile
uv sync                                    # optional; `uv run` also syncs on demand
```

The CLI is subcommand-based (`build`/`push`/`auth`), but a bare first argument that
isn't a subcommand defaults to `build`, so `playola <url>` still works. Run via the
`playola` entry point (`[project.scripts]` → `playola.cli:main`):

```sh
uv run playola <article-url>               # = `build <url>`; prompts for name if --name omitted
uv run playola <url> --name "My List" --service apple --out-dir out --model claude-sonnet-4-6
uv run playola <url> --name "My List" --push   # build, then push into Apple Music
uv run playola push out/my-list.m3u8       # push an existing .m3u8/.csv (no re-resolution)
uv run playola auth                         # one-time Apple Music browser sign-in
```

The Apple Music push needs config: `~/.config/playola/config.toml` (points to a secrets
file + `storefront`) and `~/.config/playola/credentials.toml` (`team_id`, `key_id`, `.p8`
path). `--config` / `--credentials` override those locations. See the README for setup.

Tests (pure logic only — no network/API key needed):

```sh
uv run pytest                              # all tests
uv run pytest tests/test_render.py::test_csv_has_header_and_row   # a single test
```

## Architecture

The design centers on a **pluggable streaming-service seam** and keeping all
network/LLM I/O out of the pure, testable logic.

Data flow (orchestrated by `main()` in `playola/cli.py`):

1. `extract.fetch_article(url)` → raw HTML *(network)*
2. `extract.article_to_text(html)` → stripped visible text *(pure)*
3. `extract.extract_albums(text, client, model)` → `list[AlbumRef]` — a single Claude call
   using `output_config` JSON-schema-constrained output, so the response is always a
   parseable array *(network/LLM)*
4. For each `AlbumRef`, `service.resolve_album(ref)` → `list[Track]` *(network)*
5. `render.to_csv` / `render.to_m3u` → strings written to `<slug>.csv` / `<slug>.m3u8`
6. *(optional, `--push` / `push` subcommand)* `push.push_playlist` creates the playlist in
   the user's Apple Music library *(network)*

The **push path is a second, independent seam**: it consumes `Track`s (from a live build or
re-parsed from a file by `ingest.py`) and needs nothing from the extractor. It reuses the
Apple catalog song id already embedded in each `Track.url` — the iTunes `trackViewUrl`
carries it as `?i=<id>`, and `trackId` == Apple Music catalog song id — so pushing requires
no re-resolution.

### Key layers

- `playola/models.py` — frozen dataclasses `AlbumRef` (pre-resolution, from the
  article) and `Track` (resolved on a service). These are the only types passed between
  layers, so extraction/rendering are decoupled from any specific service.
- `playola/extract.py` — deliberately split so the pure functions (`article_to_text`,
  `albums_from_response`) are testable without a network or key; only `fetch_article` and
  `extract_albums` touch I/O.
- `playola/render.py` — side-effect-free renderers returning strings; the CLI owns all
  file writing. CSV targets Soundiiz/TuneMyMusic importers; M3U carries the article URL as a
  leading comment for traceability.
- `playola/services/` — the extension point:
  - `base.py` — `MusicService` ABC; `resolve_album(ref) -> list[Track]` returns `[]` (not
    raising) on a no-confident-match miss so the CLI can continue and report skips at the end.
  - `__init__.py` — `_SERVICES` registry; `get_service(name)` / `available_services()`.
  - `apple_music.py` — the only shipped backend. Uses the free public **iTunes Search API**
    (no auth): `/search` to find the album, `/lookup` to expand it into tracks. Fuzzy
    matching in `best_album_match` weights album title above artist and skips anything below
    `MATCH_THRESHOLD`. `_get_json` backs off on 403/429 (honoring `Retry-After`).
    `catalog_id_from_url` pulls the catalog song id out of a track URL for the push path.

### Apple Music push path (the second seam)

- `playola/config.py` — layered config loader: `config.toml` (non-secret + pointers) →
  `credentials.toml` (secrets) → `token.json` (cached Music-User-Token, chmod 600). Path
  precedence is always **CLI flag > `config.toml` value > default**. `ConfigError` on any
  missing file/field. `load_token` / `save_token` own the MUT cache.
- `playola/apple_auth.py` — `developer_token` signs a short-lived ES256 JWT from the `.p8`
  (ttl clamped to Apple's ~6-month `MAX_TTL_S`); `capture_user_token` runs the one-time
  MusicKit-JS browser auth via a loopback `http.server` and caches the returned MUT.
- `playola/ingest.py` — the inverse of `render`: `parse_m3u` / `parse_csv` recover a
  `ParsedPlaylist(name, description, tracks)` so `push` can consume a prior file. Pure.
- `playola/push.py` — pure `build_create_request` (`relationships.tracks.data` with
  `type: songs`) + `partition_by_catalog_id`; `push_playlist` auths, creates the playlist
  with the first ≤`TRACK_BATCH` ids and appends the rest. `PushError` on 401 tells the user
  to re-run `playola auth`; idless tracks are skipped and reported.

### Adding a streaming service

Subclass `MusicService`, implement `resolve_album`, and register it in
`playola/services/__init__.py`. Nothing else in the codebase needs to change —
extraction and rendering only deal in `AlbumRef`/`Track`.

## Conventions and gotchas

- Default extraction model is `claude-opus-4-8` (`extract.DEFAULT_MODEL`); override per-run
  with `--model` (e.g. `claude-sonnet-4-6` for a cheaper run).
- The iTunes Search API rate-limits bursts; `playola/cli.py` sleeps `ITUNES_DELAY_S` (1s)
  between albums and each album costs two requests. Keep this in mind when changing loop timing.
- ISRC is intentionally left blank in the CSV — the iTunes Search API doesn't expose it, but
  the column is kept so importers that look for it don't choke.
- A per-album lookup failure is caught and recorded as a "missed" ref, never aborting the run;
  albums that don't resolve are printed at the end for manual add.
- Apple Music library writes require **two** tokens: a self-signed developer token (JWT) and a
  Music-User-Token obtained only via interactive browser auth. The MUT is ~6-month-lived and
  non-renewable; a `PushError` on 401 means re-run `playola auth`.
- iTunes `trackId` usually equals the Apple Music streaming catalog id, but a store-only track
  can be rejected on add. `push` skips idless tracks and reports them; a future Catalog-API/ISRC
  fallback resolver is the escape hatch if this becomes common (not yet built).
- The pure logic (config parsing, JWT signing, ingest, `build_create_request`) is unit-tested;
  the network/browser steps (Claude, iTunes, MusicKit auth, the push POSTs) are exercised by
  running the tool.
