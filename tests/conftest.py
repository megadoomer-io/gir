"""Shared fixtures for GIR tests.

All tests run with HOME and XDG_CONFIG_HOME redirected to a temp directory.
This means production code paths (~ expansion, default config location) are
exercised exactly as they run in production, but nothing touches the real
home directory.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect HOME and XDG_CONFIG_HOME to tmp_path for every test.

    Production code that resolves ~/.config/gir/ will land in
    tmp_path/.config/gir/ instead. No test touches the real home directory.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    fake_config = fake_home / ".config" / "gir"
    fake_config.mkdir(parents=True)

    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(fake_home / ".config"))

    return fake_home
