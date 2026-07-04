import csv
import io

from playola.models import Track
from playola.render import to_csv, to_m3u


def _track(**kw):
    base = dict(title="Song", artist="Artist", album="Album", url="http://x", duration_ms=200_000)
    base.update(kw)
    return Track(**base)


def test_csv_has_header_and_row():
    out = to_csv([_track()])
    rows = list(csv.reader(io.StringIO(out)))
    assert rows[0] == ["Title", "Artist", "Album", "Duration", "ISRC", "URL"]
    assert rows[1] == ["Song", "Artist", "Album", "200", "", "http://x"]


def test_csv_escapes_commas_and_quotes():
    out = to_csv([_track(title='Hey, "You"')])
    # round-trips back to the original value through the csv parser
    rows = list(csv.reader(io.StringIO(out)))
    assert rows[1][0] == 'Hey, "You"'


def test_csv_blank_duration_when_missing():
    out = to_csv([_track(duration_ms=None)])
    rows = list(csv.reader(io.StringIO(out)))
    assert rows[1][3] == ""


def test_m3u_header_and_description():
    out = to_m3u("My List", "http://article", [_track()])
    lines = out.splitlines()
    assert lines[0] == "#EXTM3U"
    assert lines[1] == "#PLAYLIST:My List"
    assert lines[2] == "# http://article"


def test_m3u_extinf_seconds_and_url():
    out = to_m3u("L", "", [_track(artist="A", title="T", duration_ms=200_000)])
    lines = out.splitlines()
    assert "#EXTINF:200,A - T" in lines
    assert "http://x" in lines


def test_m3u_missing_duration_uses_minus_one():
    out = to_m3u("L", "", [_track(duration_ms=None)])
    assert any(line.startswith("#EXTINF:-1,") for line in out.splitlines())


def test_m3u_skips_url_line_when_absent():
    out = to_m3u("L", "", [_track(url=None)])
    lines = out.splitlines()
    # the EXTINF is present but no dangling URL line follows it
    assert any(line.startswith("#EXTINF") for line in lines)
    assert "http" not in out
