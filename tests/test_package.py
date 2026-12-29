"""Smoke test: the package installs and imports."""

from importlib.metadata import version

import evalrelay


def test_version_matches_installed_metadata() -> None:
    assert evalrelay.__version__ == version("evalrelay")
