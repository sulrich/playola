from playola.models import AlbumRef
from playola.services.apple_music import best_album_match, tracks_from_lookup


def _result(artist, album, cid=1):
    return {"artistName": artist, "collectionName": album, "collectionId": cid}


def test_best_match_picks_closest():
    ref = AlbumRef(artist="SAULT", album="Untitled (Black Is)")
    results = [
        _result("Someone Else", "Black Is the New", 1),
        _result("Sault", "Untitled (Black Is)", 2),
        _result("Sault", "Untitled (Rise)", 3),
    ]
    match = best_album_match(ref, results)
    assert match is not None and match["collectionId"] == 2


def test_best_match_returns_none_below_threshold():
    ref = AlbumRef(artist="Radiohead", album="Kid A")
    results = [_result("Taylor Swift", "1989", 9)]
    assert best_album_match(ref, results) is None


def test_best_match_tolerates_case_and_punctuation():
    ref = AlbumRef(artist="the beatles", album="abbey road")
    results = [_result("The Beatles", "Abbey Road", 5)]
    match = best_album_match(ref, results)
    assert match is not None and match["collectionId"] == 5


def test_tracks_from_lookup_filters_and_orders():
    payload = [
        {"wrapperType": "collection", "collectionName": "Album"},  # the album row, skipped
        {
            "wrapperType": "track",
            "kind": "song",
            "trackName": "Second",
            "artistName": "A",
            "collectionName": "Album",
            "trackViewUrl": "u2",
            "trackTimeMillis": 1000,
            "discNumber": 1,
            "trackNumber": 2,
        },
        {
            "wrapperType": "track",
            "kind": "song",
            "trackName": "First",
            "artistName": "A",
            "collectionName": "Album",
            "trackViewUrl": "u1",
            "trackTimeMillis": 1000,
            "discNumber": 1,
            "trackNumber": 1,
        },
        {"wrapperType": "track", "kind": "music-video", "trackName": "Vid"},  # not a song
    ]
    tracks = tracks_from_lookup(payload)
    assert [t.title for t in tracks] == ["First", "Second"]


def test_tracks_from_lookup_orders_across_discs():
    def song(disc, num, name):
        return {
            "wrapperType": "track",
            "kind": "song",
            "trackName": name,
            "discNumber": disc,
            "trackNumber": num,
        }

    payload = [song(2, 1, "d2t1"), song(1, 1, "d1t1"), song(1, 2, "d1t2")]
    tracks = tracks_from_lookup(payload)
    assert [t.title for t in tracks] == ["d1t1", "d1t2", "d2t1"]
