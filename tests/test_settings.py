"""Tests for the Claude Code settings allowlist reader/writer."""

from __future__ import annotations

import json
import threading
from typing import TYPE_CHECKING

import gir.settings as settings_mod

if TYPE_CHECKING:
    from pathlib import Path


def _write_settings(path: Path, allow: list[str]) -> None:
    path.write_text(json.dumps({"permissions": {"allow": allow}}, indent=2))


class TestLoadAllow:
    def test_missing_file_returns_empty(self, tmp_path: Path) -> None:
        assert settings_mod.load_allow(tmp_path / "nope.json") == []

    def test_corrupt_file_returns_empty(self, tmp_path: Path) -> None:
        p = tmp_path / "settings.json"
        p.write_text("not json{{{")
        assert settings_mod.load_allow(p) == []

    def test_no_permissions_key_returns_empty(self, tmp_path: Path) -> None:
        p = tmp_path / "settings.json"
        p.write_text(json.dumps({"model": "x"}))
        assert settings_mod.load_allow(p) == []

    def test_reads_allow_list(self, tmp_path: Path) -> None:
        p = tmp_path / "settings.json"
        _write_settings(p, ["Bash(*)", "mcp__fetch__*"])
        assert settings_mod.load_allow(p) == ["Bash(*)", "mcp__fetch__*"]


class TestIsAllowed:
    def test_exact_match(self) -> None:
        allow = ["mcp__x__get_thing", "Read"]
        assert settings_mod.is_allowed("mcp__x__get_thing", allow) is True
        assert settings_mod.is_allowed("Read", allow) is True

    def test_not_present(self) -> None:
        assert settings_mod.is_allowed("mcp__x__get_thing", ["Read"]) is False

    def test_server_wildcard_covers_tool(self) -> None:
        allow = ["mcp__brave-search__*"]
        assert settings_mod.is_allowed("mcp__brave-search__brave_web_search", allow) is True

    def test_wildcard_does_not_cross_servers(self) -> None:
        allow = ["mcp__brave-search__*"]
        assert settings_mod.is_allowed("mcp__fetch__fetch", allow) is False


class TestAddEntries:
    def test_adds_new_entries_sorted(self, tmp_path: Path) -> None:
        p = tmp_path / "settings.json"
        _write_settings(p, ["Bash(*)"])
        result = settings_mod.add_entries(
            ["mcp__z__get", "mcp__a__list"], path=p, backup=False
        )
        assert result.added == ["mcp__z__get", "mcp__a__list"]
        allow = settings_mod.load_allow(p)
        # Existing order preserved; new entries appended sorted.
        assert allow == ["Bash(*)", "mcp__a__list", "mcp__z__get"]

    def test_skips_already_present(self, tmp_path: Path) -> None:
        p = tmp_path / "settings.json"
        _write_settings(p, ["mcp__x__get"])
        result = settings_mod.add_entries(["mcp__x__get", "mcp__y__get"], path=p, backup=False)
        assert result.added == ["mcp__y__get"]
        assert result.skipped == ["mcp__x__get"]

    def test_skips_wildcard_covered(self, tmp_path: Path) -> None:
        p = tmp_path / "settings.json"
        _write_settings(p, ["mcp__brave-search__*"])
        result = settings_mod.add_entries(
            ["mcp__brave-search__brave_web_search"], path=p, backup=False
        )
        assert result.added == []
        assert result.skipped == ["mcp__brave-search__brave_web_search"]

    def test_no_write_when_nothing_new(self, tmp_path: Path) -> None:
        p = tmp_path / "settings.json"
        _write_settings(p, ["mcp__x__get"])
        before = p.read_text()
        result = settings_mod.add_entries(["mcp__x__get"], path=p, backup=True)
        assert result.added == []
        assert result.backup_path is None
        assert p.read_text() == before  # untouched

    def test_backup_created_on_change(self, tmp_path: Path) -> None:
        p = tmp_path / "settings.json"
        _write_settings(p, ["Bash(*)"])
        result = settings_mod.add_entries(["mcp__new__get"], path=p, backup=True)
        assert result.backup_path is not None
        assert result.backup_path.exists()
        # Backup holds the pre-change content.
        assert settings_mod.load_allow(result.backup_path) == ["Bash(*)"]

    def test_preserves_other_settings_keys(self, tmp_path: Path) -> None:
        p = tmp_path / "settings.json"
        p.write_text(json.dumps({"model": "opus", "permissions": {"allow": ["Bash(*)"]}}))
        settings_mod.add_entries(["mcp__new__get"], path=p, backup=False)
        data = json.loads(p.read_text())
        assert data["model"] == "opus"

    def test_dedups_within_input(self, tmp_path: Path) -> None:
        p = tmp_path / "settings.json"
        _write_settings(p, [])
        result = settings_mod.add_entries(["mcp__x__get", "mcp__x__get"], path=p, backup=False)
        assert result.added == ["mcp__x__get"]

    def test_concurrent_writers_both_survive(self, tmp_path: Path) -> None:
        # Two gir writers adding different tools must not clobber each other.
        p = tmp_path / "settings.json"
        _write_settings(p, ["Bash(*)"])

        def add(tool: str) -> None:
            for _ in range(20):
                settings_mod.add_entries([tool], path=p, backup=False)

        threads = [
            threading.Thread(target=add, args=("mcp__a__get",)),
            threading.Thread(target=add, args=("mcp__b__list",)),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        allow = settings_mod.load_allow(p)
        assert "mcp__a__get" in allow
        assert "mcp__b__list" in allow
        assert "Bash(*)" in allow

    def test_missing_file_raises(self, tmp_path: Path) -> None:
        import pytest

        with pytest.raises(RuntimeError):
            settings_mod.add_entries(["mcp__x__get"], path=tmp_path / "nope.json", backup=False)
