import pytest

from playola.models import Track
from playola.push import (
    PushError,
    build_create_request,
    create_playlist,
    partition_by_catalog_id,
    push_playlist,
)


def _track(i, has_id=True):
    url = f"https://music.apple.com/us/album/x/1?i={1000 + i}" if has_id else None
    return Track(title=f"T{i}", artist="A", album="Album", url=url)


# --- build_create_request ----------------------------------------------------


def test_request_shape_and_song_type():
    body = build_create_request("My List", "from an article", ["111", "222"])
    assert body["attributes"]["name"] == "My List"
    assert body["attributes"]["description"] == "from an article"
    data = body["relationships"]["tracks"]["data"]
    assert data == [{"id": "111", "type": "songs"}, {"id": "222", "type": "songs"}]


def test_request_omits_blank_description():
    body = build_create_request("L", None, ["1"])
    assert "description" not in body["attributes"]
    body = build_create_request("L", "", ["1"])
    assert "description" not in body["attributes"]


# --- partition ---------------------------------------------------------------


def test_partition_splits_ids_from_idless_tracks():
    tracks = [_track(0), _track(1, has_id=False), _track(2)]
    ids, skipped = partition_by_catalog_id(tracks)
    assert ids == ["1000", "1002"]
    assert [t.title for t in skipped] == ["T1"]


# --- HTTP layer with a fake session -----------------------------------------


class _Resp:
    def __init__(self, status, payload=None):
        self.status_code = status
        self._payload = payload or {}
        self.headers = {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"http {self.status_code}")


class _Session:
    def __init__(self, status=201, playlist_id="p.abc"):
        self.status = status
        self.playlist_id = playlist_id
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append((url, json))
        if url.endswith("/playlists"):
            return _Resp(self.status, {"data": [{"id": self.playlist_id}]})
        return _Resp(200, {"data": []})


def test_create_batches_first_inline_then_appends():
    ids = [str(i) for i in range(250)]
    session = _Session()
    pid = create_playlist(session, {}, "L", None, ids, batch_size=100)

    assert pid == "p.abc"
    # one create + two appends
    assert len(session.calls) == 3
    create_url, create_body = session.calls[0]
    assert create_url.endswith("/me/library/playlists")
    assert len(create_body["relationships"]["tracks"]["data"]) == 100
    assert session.calls[1][0].endswith("/playlists/p.abc/tracks")
    assert len(session.calls[1][1]["data"]) == 100
    assert len(session.calls[2][1]["data"]) == 50


def test_create_single_batch_no_append():
    session = _Session()
    create_playlist(session, {}, "L", None, ["1", "2"], batch_size=100)
    assert len(session.calls) == 1


def test_401_raises_reauth_error():
    class Unauthorized(_Session):
        def post(self, url, headers=None, json=None, timeout=None):
            return _Resp(401)

    with pytest.raises(PushError, match="playola auth"):
        create_playlist(Unauthorized(), {}, "L", None, ["1"])


def test_push_playlist_errors_when_no_catalog_ids():
    tracks = [_track(0, has_id=False)]

    # cfg is never touched because we fail before auth; pass a bare sentinel.
    with pytest.raises(PushError, match="catalog id"):
        push_playlist(object(), "L", None, tracks, session=_Session())
