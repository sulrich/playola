"""shared data structures passed between the extraction, service, and render layers."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AlbumRef:
    """an album as named in the article, before it's resolved to a service.

    this is the hand-off between the Claude extraction step and a MusicService:
    a service takes one of these and returns the tracks it maps to.
    """

    artist: str
    album: str
    year: int | None = None


@dataclass(frozen=True)
class Track:
    """a single resolved track on a streaming service.

    duration_ms is optional because not every service/lookup reports it, and the
    renderers degrade gracefully when it's missing.
    """

    title: str
    artist: str
    album: str
    url: str | None = None
    duration_ms: int | None = None
    disc_number: int = 1
    track_number: int = 0
