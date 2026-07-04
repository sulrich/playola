"""turn an article URL into a structured list of AlbumRef via Claude.

split into three pieces so the pure ones (fetch-stripping and response-parsing)
are testable without a network or an API key:
  - fetch_article: URL -> raw HTML          (network)
  - article_to_text: HTML -> readable text  (pure)
  - albums_from_response: JSON -> AlbumRef[] (pure)
  - extract_albums: ties them together with a Claude call
"""

from __future__ import annotations

import json
from typing import Any

import anthropic
import requests
from bs4 import BeautifulSoup

from .models import AlbumRef

# opus-4-8 is the default; pass --model on the cli if you want a cheaper model
# for this (extraction is not a demanding task).
DEFAULT_MODEL = "claude-opus-4-8"

# JSON-schema-constrained output so we always get a parseable array back.
_ALBUM_SCHEMA = {
    "type": "object",
    "properties": {
        "albums": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "artist": {"type": "string"},
                    "album": {"type": "string"},
                    "year": {"type": ["integer", "null"]},
                },
                "required": ["artist", "album", "year"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["albums"],
    "additionalProperties": False,
}

_PROMPT = (
    "The following is the text of an article that recommends music albums. "
    "Extract every distinct album the article recommends. For each, give the "
    "performing artist, the album title, and the release year if the article "
    "states one (use null if it doesn't). Ignore albums mentioned only in "
    "passing for comparison - include the ones the article is actually "
    "recommending. Do not invent albums that aren't in the text.\n\n"
    "ARTICLE:\n"
)


def fetch_article(url: str, session: requests.Session | None = None) -> str:
    """download the article HTML. a browser-ish UA avoids trivial bot blocks."""
    sess = session or requests.Session()
    resp = sess.get(
        url,
        headers={"User-Agent": "Mozilla/5.0 (playola; +https://example.invalid)"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.text


def article_to_text(html: str) -> str:
    """strip an HTML page down to visible text, dropping script/style/nav noise."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "template", "svg"]):
        tag.decompose()
    text = soup.get_text("\n")
    # collapse the runs of blank lines BeautifulSoup leaves behind.
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def albums_from_response(payload: dict[str, Any]) -> list[AlbumRef]:
    """map the model's JSON object to AlbumRef, skipping incomplete rows."""
    refs: list[AlbumRef] = []
    for item in payload.get("albums", []):
        artist = (item.get("artist") or "").strip()
        album = (item.get("album") or "").strip()
        if not artist or not album:
            continue
        refs.append(AlbumRef(artist=artist, album=album, year=item.get("year")))
    return refs


def extract_albums(
    text: str,
    client: anthropic.Anthropic,
    model: str = DEFAULT_MODEL,
) -> list[AlbumRef]:
    """ask Claude to pull the album list out of the article text."""
    response = client.messages.create(
        model=model,
        max_tokens=8000,
        output_config={"format": {"type": "json_schema", "schema": _ALBUM_SCHEMA}},
        messages=[{"role": "user", "content": _PROMPT + text}],
    )
    # output_config guarantees the first text block is valid JSON matching schema.
    raw = next(b.text for b in response.content if b.type == "text")
    return albums_from_response(json.loads(raw))
