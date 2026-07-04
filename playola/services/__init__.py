"""service registry - the one place that knows every available MusicService.

to add a service: implement it, import it here, and add it to _SERVICES.
"""

from __future__ import annotations

from .apple_music import AppleMusic
from .base import MusicService

_SERVICES: dict[str, type[MusicService]] = {
    AppleMusic.name: AppleMusic,
    # "spotify": Spotify,   # TODO: drop-in - implement MusicService.resolve_album
}


def available_services() -> list[str]:
    return sorted(_SERVICES)


def get_service(name: str) -> MusicService:
    """instantiate a service by CLI name, or raise with the valid options listed."""
    try:
        cls = _SERVICES[name]
    except KeyError:
        raise ValueError(
            f"unknown service {name!r}; available: {', '.join(available_services())}"
        ) from None
    return cls()


__all__ = ["MusicService", "get_service", "available_services"]
