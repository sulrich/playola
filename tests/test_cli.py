import pytest

from playola.cli import _default_to_build, parse_args, slugify


def test_bare_url_defaults_to_build():
    assert _default_to_build(["http://x"]) == ["build", "http://x"]


def test_empty_defaults_to_build():
    assert _default_to_build([]) == ["build"]


def test_named_subcommand_untouched():
    assert _default_to_build(["push", "a.m3u8"]) == ["push", "a.m3u8"]
    assert _default_to_build(["auth"]) == ["auth"]


def test_help_not_wrapped():
    assert _default_to_build(["--help"]) == ["--help"]


def test_parse_build_carries_push_and_config_flags():
    args = parse_args(["build", "http://x", "--push", "--config", "c.toml"])
    assert args.command == "build"
    assert args.url == "http://x"
    assert args.push is True
    assert args.config == "c.toml"


def test_parse_push_subcommand():
    args = parse_args(["push", "list.csv", "--credentials", "creds.toml"])
    assert args.command == "push"
    assert args.file == "list.csv"
    assert args.credentials == "creds.toml"


def test_slugify():
    assert slugify("My Best Albums! 2025") == "my-best-albums-2025"
