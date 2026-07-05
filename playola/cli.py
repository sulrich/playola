"""generate a streaming-service playlist from an article that lists albums.

    playola https://example.com/best-albums-article      # build files
    playola <url> --push                                 # build + push to apple music
    playola push my-list.m3u8                            # push an existing file
    playola auth                                          # one-time apple music sign-in

point it at a URL and it writes <name>.csv and <name>.m3u8. with an apple
developer account configured (see `playola auth`), `--push` or the `push`
subcommand creates the playlist straight in your apple music library instead of
routing through a converter. the article URL is stored in the playlist
description/header so you can always find your way back to the source.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import anthropic

from . import apple_auth, config, extract, ingest, push, render
from .services import available_services, get_service

# politeness pause between albums - the iTunes Search API rate-limits bursts
# (roughly ~20 requests/min, and each album costs two requests).
ITUNES_DELAY_S = 1.0

#: subcommands recognised as the first token; anything else defaults to `build`
#: so the historical `playola <url>` invocation keeps working.
SUBCOMMANDS = frozenset({"build", "push", "auth"})


def slugify(name: str) -> str:
    """playlist name -> safe filename stem."""
    slug = re.sub(r"[^\w\s-]", "", name).strip().lower()
    slug = re.sub(r"[\s_-]+", "-", slug)
    return slug or "playlist"


def prompt(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        answer = input(f"{label}{suffix}: ").strip()
    except EOFError:
        answer = ""
    return answer or default


def _add_config_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", help="path to config.toml (default ~/.config/playola/config.toml)")
    p.add_argument("--credentials", help="path to the credentials file (overrides the config pointer)")


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="playola",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = p.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="build playlist files from an article URL")
    build.add_argument("url", nargs="?", help="article URL (prompted for if omitted)")
    build.add_argument("--name", help="playlist name (prompted for if omitted)")
    build.add_argument(
        "--service",
        default="apple",
        choices=available_services(),
        help="streaming service to resolve against (default: apple)",
    )
    build.add_argument("--out-dir", default=".", help="directory to write playlist files into")
    build.add_argument("--model", default=extract.DEFAULT_MODEL, help="Claude model for extraction")
    build.add_argument(
        "--push",
        action="store_true",
        help="also create the playlist in your apple music library",
    )
    _add_config_flags(build)

    push_p = sub.add_parser("push", help="push an existing .m3u8/.csv into apple music")
    push_p.add_argument("file", help="playlist file to push (.m3u8 or .csv)")
    push_p.add_argument("--name", help="playlist name (overrides the file's embedded name)")
    _add_config_flags(push_p)

    auth_p = sub.add_parser("auth", help="authorize apple music (one-time browser sign-in)")
    _add_config_flags(auth_p)

    return p.parse_args(argv)


def _default_to_build(argv: list[str]) -> list[str]:
    """prepend `build` unless the user already named a subcommand or asked for help."""
    if not argv:
        return ["build"]
    if argv[0] in SUBCOMMANDS or argv[0] in ("-h", "--help"):
        return argv
    return ["build", *argv]


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    args = parse_args(_default_to_build(raw))

    if args.command == "auth":
        return _cmd_auth(args)
    if args.command == "push":
        return _cmd_push(args)
    return _cmd_build(args)


def _cmd_build(args: argparse.Namespace) -> int:
    url = args.url or prompt("article URL")
    if not url:
        print("error: an article URL is required", file=sys.stderr)
        return 2
    name = args.name or prompt("playlist name", default="Article Playlist")

    service = get_service(args.service)
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY / profile from env

    print(f"fetching {url} ...", file=sys.stderr)
    html = extract.fetch_article(url)
    text = extract.article_to_text(html)

    print("extracting albums with Claude ...", file=sys.stderr)
    refs = extract.extract_albums(text, client, model=args.model)
    if not refs:
        print("error: Claude found no albums in that article", file=sys.stderr)
        return 1
    print(f"  found {len(refs)} albums", file=sys.stderr)

    tracks = []
    missed = []
    for i, ref in enumerate(refs, 1):
        print(f"  [{i}/{len(refs)}] {ref.artist} - {ref.album}", file=sys.stderr)
        try:
            found = service.resolve_album(ref)
        except Exception as exc:  # one bad album shouldn't discard the whole run
            print(f"      lookup failed: {exc}", file=sys.stderr)
            found = []
        if found:
            tracks.extend(found)
        else:
            missed.append(ref)
        time.sleep(ITUNES_DELAY_S)

    if not tracks:
        print("error: none of the albums resolved to tracks", file=sys.stderr)
        return 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = slugify(name)
    csv_path = out_dir / f"{stem}.csv"
    m3u_path = out_dir / f"{stem}.m3u8"
    csv_path.write_text(render.to_csv(tracks), encoding="utf-8")
    m3u_path.write_text(render.to_m3u(name, url, tracks), encoding="utf-8")

    print(
        f"\nwrote {len(tracks)} tracks from {len(refs) - len(missed)}/{len(refs)} albums:",
        file=sys.stderr,
    )
    print(f"  {csv_path}", file=sys.stderr)
    print(f"  {m3u_path}", file=sys.stderr)
    if missed:
        print("\ncouldn't confidently match (skipped):", file=sys.stderr)
        for ref in missed:
            print(f"  - {ref.artist} - {ref.album}", file=sys.stderr)

    if args.push:
        return _do_push(args, name, url, tracks)
    return 0


def _cmd_push(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.exists():
        print(f"error: file not found: {path}", file=sys.stderr)
        return 2

    text = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix in (".m3u", ".m3u8"):
        parsed = ingest.parse_m3u(text)
    elif suffix == ".csv":
        parsed = ingest.parse_csv(text)
    else:
        print(f"error: unsupported file type {suffix!r}; use .m3u8 or .csv", file=sys.stderr)
        return 2

    if not parsed.tracks:
        print(f"error: no tracks found in {path}", file=sys.stderr)
        return 1

    name = args.name or parsed.name or path.stem
    return _do_push(args, name, parsed.description, parsed.tracks)


def _cmd_auth(args: argparse.Namespace) -> int:
    try:
        cfg = config.load_config(args.config, args.credentials)
        apple_auth.capture_user_token(cfg)
    except config.ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"authorized; token cached at {cfg.token_path}", file=sys.stderr)
    return 0


def _do_push(args: argparse.Namespace, name: str, description: str | None, tracks: list) -> int:
    """shared push path for `push <file>` and `build --push`."""
    print(f"\npushing '{name}' to apple music ...", file=sys.stderr)
    try:
        cfg = config.load_config(args.config, args.credentials)
        result = push.push_playlist(cfg, name, description, tracks)
    except (config.ConfigError, push.PushError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(
        f"  added {result.added} tracks to apple music (library playlist {result.playlist_id})",
        file=sys.stderr,
    )
    if result.skipped:
        print("  skipped (no apple music catalog id):", file=sys.stderr)
        for t in result.skipped:
            print(f"    - {t.artist} - {t.title}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
