"""create a playlist directly in the user's apple music library.

the request body only needs catalog song ids, which the tracks already carry in
their store URLs (see :func:`playola.services.apple_music.catalog_id_from_url`),
so there's no resolution here - just auth, batch, and POST. the pure request
builders are separated from the HTTP calls so they're testable without a network.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Iterable, Iterator

import requests

from .apple_auth import developer_token
from .config import Config, load_token
from .models import Track
from .services.apple_music import catalog_id_from_url

API_BASE = "https://api.music.apple.com/v1"
CREATE_URL = f"{API_BASE}/me/library/playlists"
TRACKS_URL = API_BASE + "/me/library/playlists/{id}/tracks"

#: max catalog ids per request. apple accepts large batches; we stay conservative.
TRACK_BATCH = 100

#: statuses that mean "slow down", mirroring the iTunes Search API backoff.
_RATE_LIMIT_STATUS = {403, 429}


class PushError(Exception):
    """the playlist could not be created (auth rejected, nothing to push, etc.)."""


@dataclass(frozen=True)
class PushResult:
    """outcome of a push: the new library playlist id and what was/ wasn't added."""

    playlist_id: str
    added: int
    skipped: list[Track]


def _song_ref(catalog_id: str) -> dict[str, str]:
    return {"id": catalog_id, "type": "songs"}


def build_create_request(
    name: str, description: str | None, catalog_ids: Iterable[str]
) -> dict[str, Any]:
    """build the JSON body for POST /me/library/playlists (pure)."""
    attributes: dict[str, str] = {"name": name}
    if description:
        attributes["description"] = description
    return {
        "attributes": attributes,
        "relationships": {
            "tracks": {"data": [_song_ref(cid) for cid in catalog_ids]}
        },
    }


def partition_by_catalog_id(tracks: list[Track]) -> tuple[list[str], list[Track]]:
    """split tracks into (catalog ids to push, tracks with no usable id)."""
    ids: list[str] = []
    skipped: list[Track] = []
    for t in tracks:
        cid = catalog_id_from_url(t.url)
        if cid:
            ids.append(cid)
        else:
            skipped.append(t)
    return ids, skipped


def _batched(items: list[str], size: int) -> Iterator[list[str]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def create_playlist(
    session: requests.Session,
    headers: dict[str, str],
    name: str,
    description: str | None,
    catalog_ids: list[str],
    *,
    batch_size: int = TRACK_BATCH,
) -> str:
    """create the playlist with the first batch, then append the rest; return its id.

    library playlist creation takes an initial track set inline; anything beyond
    ``batch_size`` is added with follow-up POSTs to the playlist's tracks endpoint.
    """
    batches = list(_batched(catalog_ids, batch_size)) or [[]]
    resp = _post(session, CREATE_URL, headers, build_create_request(name, description, batches[0]))
    try:
        playlist_id = resp.json()["data"][0]["id"]
    except (ValueError, KeyError, IndexError) as exc:
        raise PushError(f"apple music returned no playlist id: {exc}") from exc

    for batch in batches[1:]:
        _post(
            session,
            TRACKS_URL.format(id=playlist_id),
            headers,
            {"data": [_song_ref(cid) for cid in batch]},
        )
    return playlist_id


def push_playlist(
    cfg: Config,
    name: str,
    description: str | None,
    tracks: list[Track],
    *,
    session: requests.Session | None = None,
) -> PushResult:
    """push ``tracks`` to a new library playlist named ``name``.

    tracks without a catalog id are skipped and reported (never fatal on their
    own); a 401 means the cached user token is stale - the error says to re-auth.
    """
    catalog_ids, skipped = partition_by_catalog_id(tracks)
    if not catalog_ids:
        raise PushError("none of the tracks carry an apple music catalog id to push")

    session = session or requests.Session()
    headers = _auth_headers(cfg)
    playlist_id = create_playlist(session, headers, name, description, catalog_ids)
    return PushResult(playlist_id=playlist_id, added=len(catalog_ids), skipped=skipped)


def _auth_headers(cfg: Config) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {developer_token(cfg)}",
        "Music-User-Token": load_token(cfg),
        "Content-Type": "application/json",
    }


def _post(
    session: requests.Session,
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    *,
    max_attempts: int = 5,
) -> requests.Response:
    """POST JSON with backoff on 403/429; a 401 raises a clear re-auth error."""
    last: requests.Response | None = None
    for attempt in range(max_attempts):
        last = session.post(url, headers=headers, json=body, timeout=20)
        if last.status_code == 401:
            raise PushError(
                "apple music rejected the Music-User-Token (401); run `playola auth` again"
            )
        if last.status_code in _RATE_LIMIT_STATUS:
            time.sleep(_retry_after(last, default=2 ** (attempt + 1)))
            continue
        last.raise_for_status()
        return last
    assert last is not None
    last.raise_for_status()
    return last


def _retry_after(resp: requests.Response, default: float) -> float:
    try:
        return float(resp.headers.get("Retry-After", ""))
    except ValueError:
        return default
