"""read an existing playlist file back into Tracks.

the inverse of :mod:`playola.render`: given a ``.m3u8`` or ``.csv`` that playola
(or a compatible tool) produced, recover the tracks so they can be pushed to
apple music without re-resolving anything. parsing is pure - the CLI owns file
reading - so it round-trips cleanly against the renderers.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from .models import Track
from .render import CSV_HEADER


@dataclass(frozen=True)
class ParsedPlaylist:
    """the recovered contents of a playlist file.

    ``name`` / ``description`` are None when the format doesn't carry them (CSV has
    no header for either); the CLI falls back to the filename / a flag in that case.
    """

    name: str | None
    description: str | None
    tracks: list[Track]


def _duration_ms(seconds: str) -> int | None:
    seconds = seconds.strip()
    if not seconds:
        return None
    try:
        secs = int(seconds)
    except ValueError:
        return None
    return secs * 1000 if secs >= 0 else None


def parse_m3u(text: str) -> ParsedPlaylist:
    """parse an extended M3U (as written by :func:`playola.render.to_m3u`)."""
    name: str | None = None
    description: str | None = None
    tracks: list[Track] = []
    pending: dict[str, object] | None = None  # from an #EXTINF awaiting its URL line

    def flush(url: str | None) -> None:
        nonlocal pending
        info = pending or {}
        tracks.append(
            Track(
                title=str(info.get("title", "")),
                artist=str(info.get("artist", "")),
                album="",  # M3U carries no album; ok - only title/url matter downstream
                url=url,
                duration_ms=info.get("duration_ms"),  # type: ignore[arg-type]
            )
        )
        pending = None

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line == "#EXTM3U":
            continue
        if line.startswith("#PLAYLIST:"):
            name = line[len("#PLAYLIST:"):].strip() or None
        elif line.startswith("#EXTINF:"):
            if pending is not None:  # previous EXTINF had no URL line - keep it anyway
                flush(None)
            pending = _parse_extinf(line)
        elif line.startswith("#"):
            # the leading "# <url>" comment carries the source article URL.
            if description is None:
                description = line.lstrip("#").strip() or None
        else:
            flush(line)  # a bare line is a URL for the preceding EXTINF

    if pending is not None:
        flush(None)
    return ParsedPlaylist(name=name, description=description, tracks=tracks)


def _parse_extinf(line: str) -> dict[str, object]:
    """`#EXTINF:<secs>,<artist> - <title>` -> {duration_ms, artist, title}."""
    body = line[len("#EXTINF:"):]
    secs, _, label = body.partition(",")
    artist, sep, title = label.partition(" - ")
    if not sep:  # no " - " separator: treat the whole label as the title
        artist, title = "", label
    return {
        "duration_ms": _duration_ms(secs),
        "artist": artist.strip(),
        "title": title.strip(),
    }


def parse_csv(text: str) -> ParsedPlaylist:
    """parse a CSV as written by :func:`playola.render.to_csv` (matched by header)."""
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        return ParsedPlaylist(name=None, description=None, tracks=[])

    header = rows[0]
    index = {col: i for i, col in enumerate(header)}
    # tolerate a headerless file that happens to start with data by falling back
    # to the known column order.
    if not all(col in index for col in ("Title", "Artist")):
        index = {col: i for i, col in enumerate(CSV_HEADER)}
        data_rows = rows
    else:
        data_rows = rows[1:]

    def cell(row: list[str], col: str) -> str:
        i = index.get(col)
        return row[i] if i is not None and i < len(row) else ""

    tracks = [
        Track(
            title=cell(row, "Title"),
            artist=cell(row, "Artist"),
            album=cell(row, "Album"),
            url=cell(row, "URL") or None,
            duration_ms=_duration_ms(cell(row, "Duration")),
        )
        for row in data_rows
        if any(c.strip() for c in row)
    ]
    return ParsedPlaylist(name=None, description=None, tracks=tracks)
