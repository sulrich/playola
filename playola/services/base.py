"""the pluggable streaming-service seam.

adding a new service (Spotify, Tidal, ...) is: subclass MusicService, implement
resolve_album, and register it in services/__init__.py. nothing else in the code
base needs to know the difference.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import AlbumRef, Track


class MusicService(ABC):
    """resolves article album references to concrete streaming-service tracks."""

    #: short, lowercase name used on the CLI (e.g. "apple").
    name: str = ""

    @abstractmethod
    def resolve_album(self, ref: AlbumRef) -> list[Track]:
        """return the album's tracks in play order, or [] if no confident match.

        returning [] (rather than raising) for a miss lets the caller keep going
        through the rest of the list and report what didn't resolve at the end.
        """
        raise NotImplementedError
