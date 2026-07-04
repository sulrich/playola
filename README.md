# playola

point it at an article that lists albums, get back a playlist file you can import
into your streaming service. claude reads the article and pulls out the
artist/album list, then each album is resolved to its real tracks and written to
a CSV + M3U you can import.

apple music ships first (resolved via the free, public itunes search API - no
apple developer account, no auth). the service layer is pluggable, so other
services can be added without touching the rest of the code.

## install

install it as a standalone command with [uv](https://docs.astral.sh/uv/) (or
`pipx`, or plain `pip`):

```sh
uv tool install playola        # or: pipx install playola  /  pip install playola
```

then point it at an anthropic key. playola uses the standard anthropic sdk, so it
picks up whatever auth the sdk already sees - the simplest is an env var:

```sh
export ANTHROPIC_API_KEY=sk-ant-...
```

## usage

```sh
playola https://example.com/best-albums-article
```

it prompts for a playlist name (the article URL is stored in the playlist
description so you can always trace it back), then writes two files into the
output directory:

- `<name>.csv` - import via a converter such as [soundiiz](https://soundiiz.com)
  or [tunemymusic](https://www.tunemymusic.com) (both have free tiers), which
  push the playlist straight into apple music. columns are `Title, Artist, Album,
  Duration, ISRC, URL`.
- `<name>.m3u8` - an extended M3U with the apple music track URLs, importable by
  the macos music app and most players.

flags:

| flag | default | meaning |
|------|---------|---------|
| `url` (positional) | prompted | the article URL |
| `--name` | prompted | playlist name |
| `--service` | `apple` | streaming service to resolve against |
| `--out-dir` | `.` | where to write the files |
| `--model` | `claude-opus-4-8` | claude model for extraction (or set `--model claude-sonnet-4-6` for a cheaper run) |

albums that can't be confidently matched are skipped and listed at the end so you
know what to add by hand.

## why CSV/M3U instead of pushing straight into apple music?

creating a streaming playlist directly in apple music requires the apple music
API: a paid apple developer account to mint a developer token, plus an
interactive browser auth for the per-user token. that's a lot of friction for a
"point at a URL" tool, and it doesn't travel to other services. resolving to a
portable CSV/M3U keeps setup at zero and works across services via the common
converter tools. if the one manual import click ever becomes annoying, the
service seam leaves room to add a direct-API backend later.

## adding another streaming service

1. subclass `MusicService` (`playola/services/base.py`) and implement
   `resolve_album(ref) -> list[Track]`.
2. register it in `playola/services/__init__.py`.

that's the whole contract - extraction and rendering don't care which service
produced the tracks.

## from source

working on playola itself? clone the repo and let uv manage the environment - no
venv to set up by hand:

```sh
git clone https://github.com/sulrich/playola
cd playola
uv run playola https://example.com/best-albums-article    # run it
uv run pytest                                             # run the tests
```

the tests cover the pure logic (CSV/M3U rendering, album match scoring, track
ordering, HTML-to-text, response parsing). the network calls (claude, itunes) are
exercised by running the tool.
</content>
