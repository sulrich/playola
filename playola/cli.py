"""generate a streaming-service playlist from an article that lists albums.

    uv run playola https://example.com/best-albums-article

point it at a URL, give it a playlist name, and it writes <name>.csv and
<name>.m3u8 you can import into Apple Music (via Soundiiz/TuneMyMusic or the
Music app). the article URL is stored in the playlist description/header so you
can always find your way back to the source.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import anthropic

from . import extract, render
from .services import available_services, get_service

# politeness pause between albums - the iTunes Search API rate-limits bursts
# (roughly ~20 requests/min, and each album costs two requests).
ITUNES_DELAY_S = 1.0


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


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("url", nargs="?", help="article URL (prompted for if omitted)")
    p.add_argument("--name", help="playlist name (prompted for if omitted)")
    p.add_argument(
        "--service",
        default="apple",
        choices=available_services(),
        help="streaming service to resolve against (default: apple)",
    )
    p.add_argument("--out-dir", default=".", help="directory to write playlist files into")
    p.add_argument("--model", default=extract.DEFAULT_MODEL, help="Claude model for extraction")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])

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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
