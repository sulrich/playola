from playola.extract import albums_from_response, article_to_text


def test_article_to_text_strips_scripts_and_styles():
    html = """
        <html><head><style>.x{color:red}</style></head>
        <body><script>var x=1;</script>
        <h1>Best Albums</h1><p>Kid A by Radiohead</p></body></html>
    """
    text = article_to_text(html)
    assert "Best Albums" in text
    assert "Kid A by Radiohead" in text
    assert "var x" not in text
    assert "color:red" not in text


def test_article_to_text_collapses_blank_lines():
    html = "<p>one</p>\n\n\n<p>two</p>"
    assert article_to_text(html) == "one\ntwo"


def test_albums_from_response_maps_and_trims():
    payload = {
        "albums": [
            {"artist": "  Radiohead ", "album": "Kid A", "year": 2000},
            {"artist": "Sault", "album": "Untitled (Rise)", "year": None},
        ]
    }
    refs = albums_from_response(payload)
    assert refs[0].artist == "Radiohead"
    assert refs[0].year == 2000
    assert refs[1].year is None


def test_albums_from_response_skips_incomplete_rows():
    payload = {"albums": [{"artist": "", "album": "X", "year": None}, {"artist": "A", "album": "", "year": None}]}
    assert albums_from_response(payload) == []


def test_albums_from_response_handles_missing_key():
    assert albums_from_response({}) == []
