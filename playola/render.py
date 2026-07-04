"""pure renderers: a list of Tracks -> importable playlist text.

both renderers are deliberately side-effect free (they return strings) so they're
trivial to test and the CLI owns all the file writing.
"""

from __future__ import annotations

import csv
import io

from .models import Track

CSV_HEADER = ["Title", "Artist", "Album", "Duration", "ISRC", "URL"]


def to_csv(tracks: list[Track]) -> str:
    """render a CSV that Soundiiz / TuneMyMusic (and most importers) accept.

    Title + Artist are the only fields those services strictly need to match a
    track; Album/Duration/URL are included to improve match accuracy and give the
    user something readable. ISRC is left blank - the iTunes Search API doesn't
    expose it - but the column is kept so importers that look for it don't choke.
    """
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_HEADER)
    for t in tracks:
        writer.writerow(
            [
                t.title,
                t.artist,
                t.album,
                _seconds(t.duration_ms) or "",
                "",  # ISRC - not available from the iTunes Search API
                t.url or "",
            ]
        )
    return buf.getvalue()


def to_m3u(name: str, description: str, tracks: list[Track]) -> str:
    """render an extended M3U (.m3u8) playlist.

    the article URL rides along as a leading comment so the file is
    self-documenting even though M3U has no real 'description' field.
    """
    lines = ["#EXTM3U", f"#PLAYLIST:{name}"]
    if description:
        lines.append(f"# {description}")
    for t in tracks:
        secs = _seconds(t.duration_ms)
        lines.append(f"#EXTINF:{secs if secs is not None else -1},{t.artist} - {t.title}")
        # a URL is the only playable reference we have; skip tracks without one
        # rather than emit a dangling EXTINF.
        if t.url:
            lines.append(t.url)
    return "\n".join(lines) + "\n"


def _seconds(duration_ms: int | None) -> int | None:
    """milliseconds -> whole seconds, rounded; None passes through."""
    if duration_ms is None:
        return None
    return round(duration_ms / 1000)
