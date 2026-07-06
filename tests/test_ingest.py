import pytest

from playola.ingest import parse_csv, parse_m3u
from playola.models import Track
from playola.render import to_csv, to_m3u
from playola.services.apple_music import catalog_id_from_url

APPLE_URL = "https://music.apple.com/us/album/song/1440913659?i=1440913722"


def _track(**kw):
    base = dict(
        title="Song", artist="Artist", album="Album", url=APPLE_URL, duration_ms=200_000
    )
    base.update(kw)
    return Track(**base)


# --- catalog_id_from_url -----------------------------------------------------


def test_catalog_id_from_query_param():
    assert catalog_id_from_url(APPLE_URL) == "1440913722"


def test_catalog_id_from_ampersand_param():
    url = "https://music.apple.com/us/album/x/1?l=en&i=987654321"
    assert catalog_id_from_url(url) == "987654321"


def test_catalog_id_none_when_absent():
    assert catalog_id_from_url("https://music.apple.com/us/album/x/1") is None
    assert catalog_id_from_url(None) is None


# --- M3U ---------------------------------------------------------------------


def test_parse_m3u_recovers_name_description_and_track():
    text = to_m3u("My List", "http://article", [_track(artist="A", title="T")])
    parsed = parse_m3u(text)

    assert parsed.name == "My List"
    assert parsed.description == "http://article"
    assert len(parsed.tracks) == 1
    assert parsed.tracks[0].artist == "A"
    assert parsed.tracks[0].title == "T"
    assert parsed.tracks[0].url == APPLE_URL


def test_parse_m3u_track_without_url_kept():
    text = to_m3u("L", "", [_track(url=None)])
    parsed = parse_m3u(text)
    assert len(parsed.tracks) == 1
    assert parsed.tracks[0].url is None


# --- CSV ---------------------------------------------------------------------


def test_parse_csv_recovers_tracks():
    text = to_csv([_track(title="One"), _track(title="Two", duration_ms=None)])
    parsed = parse_csv(text)

    assert [t.title for t in parsed.tracks] == ["One", "Two"]
    assert parsed.tracks[0].duration_ms == 200_000
    assert parsed.tracks[1].duration_ms is None
    assert parsed.tracks[0].url == APPLE_URL


def test_parse_csv_empty_input():
    assert parse_csv("").tracks == []


# --- round-trip --------------------------------------------------------------


@pytest.mark.parametrize("render,parse", [(to_csv, parse_csv)])
def test_csv_render_ingest_round_trip(render, parse):
    tracks = [_track(title="A"), _track(title="B", artist="Beta")]
    parsed = parse(render(tracks))
    got = [(t.title, t.artist, t.album, t.url) for t in parsed.tracks]
    want = [(t.title, t.artist, t.album, t.url) for t in tracks]
    assert got == want


def test_m3u_round_trip_preserves_catalog_ids():
    tracks = [_track(title="A"), _track(title="B")]
    parsed = parse_m3u(to_m3u("L", "src", tracks))
    ids = [catalog_id_from_url(t.url) for t in parsed.tracks]
    assert ids == ["1440913722", "1440913722"]
