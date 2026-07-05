
# ==== 2026-07-05 — Apple Music push ====

# Direct Apple Music playlist push for playola

start time: 2026-07-05
end time: 2026-07-05

## overview

Add a direct-to-Apple-Music path so playola can create a playlist in the user's
library instead of stopping at `.csv`/`.m3u8` + a manual Soundiiz/TuneMyMusic import.

Two leverage points keep this small:

1. The catalog song id the playlist API needs is already embedded in every
   `Track.url` (the iTunes `trackViewUrl` carries it as `?i=<id>`, and iTunes
   `trackId` == Apple Music catalog song id). Push needs **no new resolution** —
   it parses the id we already have, from live tracks or a prior `.m3u8`/`.csv`.
2. The only unavoidable manual step is a one-time interactive browser
   authorization to capture a Music-User-Token (MUT); the developer token (JWT)
   is signed locally from the `.p8` key.

Full approved plan: `~/.claude/plans/linked-enchanting-gray.md`.

## config layout (prescriptive)

- `config.toml` — non-secret; default `~/.config/playola/config.toml`; `--config` overrides.
  Fields: `credentials_path`, `token_path`, `storefront`.
- `credentials.toml` (secrets) — `team_id`, `key_id`, `private_key_path` (`.p8`).
  Default `~/.config/playola/credentials.toml`; path = `--credentials` > config value > default.
- `token.json` — runtime MUT cache, `chmod 600`; path = `token_path` in config or default.

## stage 1: config + apple credentials
**goal**: layered config -> credentials -> cached MUT loading, with flag/env/default precedence.
**success criteria**: merge works; `--credentials` overrides config pointer; missing field errors clearly.
**tests**: tests/test_config.py — merge, precedence, `$PLAYOLA_CONFIG`, missing-field, path expansion.
**status**: complete

## stage 2: developer token (JWT) + MUT capture
**goal**: `developer_token(cfg)` ES256 JWT; `capture_user_token(cfg)` via local http.server + MusicKit JS.
**success criteria**: token verifies against its EC public key with expected claims; `auth` writes token.json.
**tests**: tests/test_apple_auth.py — sign/verify header+claims, exp clamp.
**status**: complete

## stage 3: ingest m3u8/csv -> tracks
**goal**: `parse_m3u`/`parse_csv` -> ParsedPlaylist; `catalog_id_from_url` helper.
**success criteria**: parsing playola's own output recovers the same tracks + ids.
**tests**: tests/test_ingest.py — m3u & csv parse, id extraction, render->ingest round-trip.
**status**: complete

## stage 4: build request + push to library
**goal**: pure `build_create_request`; `push_playlist` POST with batching, backoff, 401 re-auth error.
**success criteria**: exact JSON shape; batch splits at cap; missing-id tracks skipped/reported.
**tests**: tests/test_push.py — request shape, type:songs, batch boundaries, empty-id skip.
**status**: complete

## stage 5: CLI subcommands + --push + README
**goal**: `build`/`push`/`auth` subcommands (default to build), `--config`/`--credentials`, `--push` flag.
**success criteria**: `auth`, `push <file>`, `<url> --push` all work end to end.
**tests**: manual end-to-end against a real account.
**status**: complete

## commit log
- a923ab6 add layered config + credential loading (stage 1)
- 85cd8dc add developer-token signing + browser MUT capture (stage 2)
- 016e2b4 ingest m3u8/csv back into tracks (stage 3)
- cea612f push tracks to an apple music library playlist (stage 4)
- (stage 5) CLI subcommands + --push + README/CLAUDE.md docs

## notes / follow-ups
- Pure logic is unit-tested (55 tests). The MusicKit browser auth and the push POSTs are
  exercised by running the tool against a real Apple Developer account — not yet verified
  end-to-end here (needs the user's `.p8` + interactive sign-in).
- Watch for store-only `trackId`s rejected on add; a Catalog-API/ISRC fallback resolver is the
  documented escape hatch if it proves common.
