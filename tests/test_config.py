import json

import pytest

from playola import config
from playola.config import Config, ConfigError


def _write(dir_path, name, text):
    p = dir_path / name
    p.write_text(text, encoding="utf-8")
    return p


def _creds_toml(key_path):
    return (
        'team_id = "TEAM123456"\n'
        'key_id = "KEY7890"\n'
        f'private_key_path = "{key_path}"\n'
    )


@pytest.fixture
def key_file(tmp_path):
    # the loader only checks the .p8 exists, not that it's a valid key.
    return _write(tmp_path, "AuthKey.p8", "-----BEGIN PRIVATE KEY-----\n")


def test_loads_via_config_pointer(tmp_path, key_file):
    creds = _write(tmp_path, "credentials.toml", _creds_toml(key_file))
    cfg_file = _write(
        tmp_path, "config.toml", f'credentials_path = "{creds}"\nstorefront = "gb"\n'
    )

    cfg = config.load_config(config_path=cfg_file)

    assert cfg.team_id == "TEAM123456"
    assert cfg.key_id == "KEY7890"
    assert cfg.private_key_path == key_file
    assert cfg.storefront == "gb"


def test_storefront_defaults_when_absent(tmp_path, key_file):
    creds = _write(tmp_path, "credentials.toml", _creds_toml(key_file))
    cfg_file = _write(tmp_path, "config.toml", f'credentials_path = "{creds}"\n')

    cfg = config.load_config(config_path=cfg_file)

    assert cfg.storefront == config.DEFAULT_STOREFRONT


def test_credentials_flag_overrides_config_pointer(tmp_path, key_file):
    # config points at one creds file, the flag points at another -> flag wins.
    pointed = _write(tmp_path, "pointed.toml", _creds_toml(key_file))
    flagged = _write(
        tmp_path,
        "flagged.toml",
        'team_id = "FLAG"\nkey_id = "FLAGKEY"\n'
        f'private_key_path = "{key_file}"\n',
    )
    cfg_file = _write(tmp_path, "config.toml", f'credentials_path = "{pointed}"\n')

    cfg = config.load_config(config_path=cfg_file, credentials_path=flagged)

    assert cfg.team_id == "FLAG"


def test_config_path_from_env(tmp_path, key_file, monkeypatch):
    creds = _write(tmp_path, "credentials.toml", _creds_toml(key_file))
    cfg_file = _write(tmp_path, "config.toml", f'credentials_path = "{creds}"\n')
    monkeypatch.setenv(config.CONFIG_ENV, str(cfg_file))

    cfg = config.load_config()

    assert cfg.team_id == "TEAM123456"


def test_missing_required_field_raises(tmp_path, key_file):
    creds = _write(
        tmp_path, "credentials.toml", f'team_id = "T"\nprivate_key_path = "{key_file}"\n'
    )
    cfg_file = _write(tmp_path, "config.toml", f'credentials_path = "{creds}"\n')

    with pytest.raises(ConfigError, match="key_id"):
        config.load_config(config_path=cfg_file)


def test_missing_private_key_file_raises(tmp_path):
    creds = _write(
        tmp_path, "credentials.toml", _creds_toml(tmp_path / "does-not-exist.p8")
    )
    cfg_file = _write(tmp_path, "config.toml", f'credentials_path = "{creds}"\n')

    with pytest.raises(ConfigError, match="private key file not found"):
        config.load_config(config_path=cfg_file)


def test_explicit_missing_config_raises(tmp_path):
    with pytest.raises(ConfigError, match="config file not found"):
        config.load_config(config_path=tmp_path / "nope.toml")


def _cfg(tmp_path):
    return Config(
        team_id="T",
        key_id="K",
        private_key_path=tmp_path / "k.p8",
        storefront="us",
        token_path=tmp_path / "token.json",
    )


def test_save_and_load_token_round_trip(tmp_path):
    cfg = _cfg(tmp_path)
    config.save_token(cfg, "mut-abc")
    assert config.load_token(cfg) == "mut-abc"


def test_saved_token_is_owner_only(tmp_path):
    cfg = _cfg(tmp_path)
    config.save_token(cfg, "mut-abc")
    assert (cfg.token_path.stat().st_mode & 0o777) == 0o600


def test_load_token_missing_tells_user_to_auth(tmp_path):
    cfg = _cfg(tmp_path)
    with pytest.raises(ConfigError, match="playola auth"):
        config.load_token(cfg)


def test_load_token_rejects_empty(tmp_path):
    cfg = _cfg(tmp_path)
    cfg.token_path.write_text(json.dumps({"music_user_token": ""}), encoding="utf-8")
    with pytest.raises(ConfigError, match="empty token"):
        config.load_token(cfg)
