"""Apple Music support via the free, public iTunes Search API (no auth needed).

the iTunes Search API returns the same catalog IDs and store URLs that Apple Music
uses, so an M3U/CSV built from it imports cleanly via converters like Soundiiz or
the Music app. two calls per album: /search to find the album, /lookup to expand
it into tracks.
"""

from __future__ import annotations

import re
import time
from difflib import SequenceMatcher
from typing import Any

import requests

from ..models import AlbumRef, Track
from .base import MusicService

SEARCH_URL = "https://itunes.apple.com/search"
LOOKUP_URL = "https://itunes.apple.com/lookup"

#: below this combined artist+album similarity we treat it as "no confident match"
#: and skip the album rather than pollute the playlist with a wrong record.
MATCH_THRESHOLD = 0.62


#: the catalog song id rides in the trackViewUrl as an `i=<digits>` query param,
#: e.g. https://music.apple.com/us/album/name/1440913659?i=1440913722
_CATALOG_ID_RE = re.compile(r"[?&]i=(\d+)")


def catalog_id_from_url(url: str | None) -> str | None:
    """extract the apple music catalog song id embedded in a track's store URL.

    this is the same numeric id the playlist API wants in
    ``relationships.tracks.data`` (with ``type: songs``), so a playlist built by
    playola already carries everything push needs - no re-resolution required.
    returns None when the URL is absent or carries no `i=` param.
    """
    if not url:
        return None
    m = _CATALOG_ID_RE.search(url)
    return m.group(1) if m else None


def _normalize(s: str) -> str:
    """lowercase, drop punctuation, collapse whitespace - for fuzzy comparison."""
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return s.strip()


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, _normalize(a), _normalize(b)).ratio()


def best_album_match(ref: AlbumRef, results: list[dict[str, Any]]) -> dict[str, Any] | None:
    """pick the search result that best matches the article's album reference.

    album title is weighted a bit higher than artist because articles more often
    get the artist name loosely right (e.g. "Sault" vs "SAULT") than the album.
    returns None when nothing clears MATCH_THRESHOLD.
    """
    best: dict[str, Any] | None = None
    best_score = 0.0
    for r in results:
        artist_r = _ratio(ref.artist, r.get("artistName", ""))
        album_r = _ratio(ref.album, r.get("collectionName", ""))
        score = 0.6 * album_r + 0.4 * artist_r
        if score > best_score:
            best_score = score
            best = r
    return best if best_score >= MATCH_THRESHOLD else None


def tracks_from_lookup(results: list[dict[str, Any]]) -> list[Track]:
    """turn an iTunes /lookup payload into ordered Track objects.

    the payload's first element is the collection; the rest are its songs. we keep
    only track rows and sort by (disc, track) so albums play in the intended order.
    """
    tracks: list[Track] = []
    for r in results:
        if r.get("wrapperType") != "track" or r.get("kind") != "song":
            continue
        tracks.append(
            Track(
                title=r.get("trackName", ""),
                artist=r.get("artistName", ""),
                album=r.get("collectionName", ""),
                url=r.get("trackViewUrl"),
                duration_ms=r.get("trackTimeMillis"),
                disc_number=r.get("discNumber", 1) or 1,
                track_number=r.get("trackNumber", 0) or 0,
            )
        )
    tracks.sort(key=lambda t: (t.disc_number, t.track_number))
    return tracks


class AppleMusic(MusicService):
    name = "apple"

    def __init__(self, country: str = "US", session: requests.Session | None = None):
        self.country = country
        self._session = session or requests.Session()

    def resolve_album(self, ref: AlbumRef) -> list[Track]:
        term = f"{ref.artist} {ref.album}".strip()
        search = self._get_json(
            SEARCH_URL,
            {"term": term, "entity": "album", "media": "music", "limit": 8, "country": self.country},
        )
        match = best_album_match(ref, search.get("results", []))
        if not match:
            return []
        lookup = self._get_json(
            LOOKUP_URL,
            {"id": match["collectionId"], "entity": "song", "country": self.country},
        )
        return tracks_from_lookup(lookup.get("results", []))

    #: statuses the iTunes Search API uses when it wants us to slow down.
    _RATE_LIMIT_STATUS = {403, 429}

    def _get_json(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        """GET with exponential backoff on the API's rate-limit responses (403/429).

        honors a Retry-After header when present; otherwise backs off 2s, 4s, 8s...
        """
        last: requests.Response | None = None
        for attempt in range(5):
            last = self._session.get(url, params=params, timeout=15)
            if last.status_code in self._RATE_LIMIT_STATUS:
                time.sleep(self._retry_after(last, default=2 ** (attempt + 1)))
                continue
            last.raise_for_status()
            return last.json()
        # exhausted retries - surface the last response's error to the caller.
        assert last is not None
        last.raise_for_status()
        return {}

    @staticmethod
    def _retry_after(resp: requests.Response, default: float) -> float:
        try:
            return float(resp.headers.get("Retry-After", ""))
        except ValueError:
            return default
