"""layered configuration for the apple music push path.

three files, all defaulting under ``~/.config/playola/``:

- ``config.toml``      - non-secret settings plus pointers to the other two files
- ``credentials.toml`` - the apple developer secrets (team id, key id, .p8 path)
- ``token.json``       - the runtime-captured Music-User-Token cache (chmod 600)

the location of each file resolves with a fixed precedence: an explicit CLI flag
wins, then a value in ``config.toml``, then the built-in default. keeping the
hand-authored secrets and the volatile, tool-written user token in separate files
means playola never has to rewrite a file the user manages.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:  # py >= 3.11
    import tomllib
except ModuleNotFoundError:  # py < 3.11 - provided by the `tomli` backport
    import tomli as tomllib

DEFAULT_DIR = Path("~/.config/playola")
DEFAULT_CONFIG = DEFAULT_DIR / "config.toml"
DEFAULT_CREDENTIALS = DEFAULT_DIR / "credentials.toml"
DEFAULT_TOKEN = DEFAULT_DIR / "token.json"
DEFAULT_STOREFRONT = "us"

#: env var holding a config path, used when no --config flag is given.
CONFIG_ENV = "PLAYOLA_CONFIG"

#: key under which the Music-User-Token is stored in token.json.
_TOKEN_KEY = "music_user_token"


class ConfigError(Exception):
    """a configuration file is missing, unreadable, or missing a required field."""


@dataclass(frozen=True)
class Config:
    """resolved settings needed to sign a developer token and push a playlist."""

    team_id: str
    key_id: str
    private_key_path: Path
    storefront: str
    token_path: Path


def _expand(p: str | Path) -> Path:
    return Path(p).expanduser()


def _load_toml(path: Path, *, required: bool) -> dict[str, Any]:
    """parse a TOML file. missing is an error only when ``required``."""
    if not path.exists():
        if required:
            raise ConfigError(f"config file not found: {path}")
        return {}
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"could not read {path}: {exc}") from exc


def load_config(
    config_path: str | Path | None = None,
    credentials_path: str | Path | None = None,
) -> Config:
    """load and merge the config + credentials files into a :class:`Config`.

    ``config_path`` / ``credentials_path`` are the CLI-flag overrides; either may
    be ``None`` to fall back to ``$PLAYOLA_CONFIG`` / the config's pointer / the
    built-in defaults. raises :class:`ConfigError` with a specific message when a
    required file or field is missing.
    """
    # config.toml is required only when explicitly requested; a bare install can
    # run entirely off a --credentials flag with everything else defaulted.
    cfg_explicit = config_path is not None or os.environ.get(CONFIG_ENV)
    cfg_file = _expand(config_path or os.environ.get(CONFIG_ENV) or DEFAULT_CONFIG)
    cfg = _load_toml(cfg_file, required=bool(cfg_explicit))

    storefront = cfg.get("storefront", DEFAULT_STOREFRONT)
    token_path = _expand(cfg.get("token_path", DEFAULT_TOKEN))

    creds_file = _expand(
        credentials_path or cfg.get("credentials_path") or DEFAULT_CREDENTIALS
    )
    creds = _load_toml(creds_file, required=True)

    missing = [k for k in ("team_id", "key_id", "private_key_path") if not creds.get(k)]
    if missing:
        raise ConfigError(
            f"{creds_file} is missing required field(s): {', '.join(missing)}"
        )

    key_path = _expand(creds["private_key_path"])
    if not key_path.exists():
        raise ConfigError(f"private key file not found: {key_path}")

    return Config(
        team_id=str(creds["team_id"]),
        key_id=str(creds["key_id"]),
        private_key_path=key_path,
        storefront=str(storefront),
        token_path=token_path,
    )


def load_token(cfg: Config) -> str:
    """return the cached Music-User-Token, or raise telling the user to authorize."""
    if not cfg.token_path.exists():
        raise ConfigError(
            f"no Music-User-Token cached at {cfg.token_path}; run `playola auth` first"
        )
    try:
        data = json.loads(cfg.token_path.read_text(encoding="utf-8"))
        token = data[_TOKEN_KEY]
    except (OSError, ValueError, KeyError) as exc:
        raise ConfigError(
            f"could not read token from {cfg.token_path}: {exc}; run `playola auth` again"
        ) from exc
    if not token:
        raise ConfigError(f"empty token in {cfg.token_path}; run `playola auth` again")
    return str(token)


def save_token(cfg: Config, token: str) -> None:
    """cache a freshly captured Music-User-Token, readable only by the owner."""
    cfg.token_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.token_path.write_text(
        json.dumps({_TOKEN_KEY: token}, indent=2) + "\n", encoding="utf-8"
    )
    cfg.token_path.chmod(0o600)
