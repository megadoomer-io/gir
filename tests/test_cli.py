"""Tests for the gir CLI (stats + promote)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

import gir.cli as cli_mod
import gir.tally as tally_mod

if TYPE_CHECKING:
    from pathlib import Path


def _record(config_dir: Path, tool: str, project: str, n: int, action_type: str = "") -> None:
    store = tally_mod.TallyStore()
    for _ in range(n):
        store.record(action_type=action_type, skeleton=tool, project=project, config_dir=config_dir)


def _tallies_dir(home: Path) -> Path:
    return home / ".config" / "gir" / "tallies"


def _write_claude_settings(home: Path, allow: list[str]) -> Path:
    claude = home / ".claude"
    claude.mkdir(parents=True, exist_ok=True)
    path = claude / "settings.json"
    path.write_text(json.dumps({"permissions": {"allow": allow}}, indent=2))
    return path


class TestStats:
    def test_empty(self, isolated_home: Path, capsys: pytest.CaptureFixture[str]) -> None:
        rc = cli_mod.main(["stats"])
        assert rc == 0
        assert "No usage recorded" in capsys.readouterr().out

    def test_lists_by_count(self, isolated_home: Path, capsys: pytest.CaptureFixture[str]) -> None:
        td = _tallies_dir(isolated_home)
        _record(td, "Read", "proj", 40)
        _record(td, "mcp__x__get", "proj", 5)
        rc = cli_mod.main(["stats"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "Read" in out
        assert "mcp__x__get" in out
        # Read (40) ranks above mcp__x__get (5)
        assert out.index("Read") < out.index("mcp__x__get")

    def test_top_limit(self, isolated_home: Path, capsys: pytest.CaptureFixture[str]) -> None:
        td = _tallies_dir(isolated_home)
        for i in range(5):
            _record(td, f"mcp__x__get_{i}", "proj", 10 - i)
        cli_mod.main(["stats", "--top", "2"])
        out = capsys.readouterr().out
        assert "mcp__x__get_0" in out
        assert "mcp__x__get_4" not in out


class TestPromoteDryRun:
    def test_lists_candidates_without_writing(
        self, isolated_home: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        td = _tallies_dir(isolated_home)
        _record(td, "mcp__plugin_github_github__list_issues", "proj", 5)
        settings_path = _write_claude_settings(isolated_home, ["Bash(*)"])
        before = settings_path.read_text()

        rc = cli_mod.main(["promote"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "mcp__plugin_github_github__list_issues" in out
        assert "dry run" in out
        # No write happened.
        assert settings_path.read_text() == before

    def test_nothing_to_promote(self, isolated_home: Path, capsys: pytest.CaptureFixture[str]) -> None:
        _write_claude_settings(isolated_home, ["Bash(*)"])
        rc = cli_mod.main(["promote"])
        assert rc == 0
        assert "Nothing to promote" in capsys.readouterr().out

    def test_write_tool_not_offered(self, isolated_home: Path, capsys: pytest.CaptureFixture[str]) -> None:
        td = _tallies_dir(isolated_home)
        _record(td, "mcp__plugin_github_github__create_issue", "proj", 20)
        _write_claude_settings(isolated_home, [])
        cli_mod.main(["promote"])
        assert "Nothing to promote" in capsys.readouterr().out


class TestPromoteApply:
    def test_apply_writes_and_backs_up(
        self, isolated_home: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        td = _tallies_dir(isolated_home)
        _record(td, "mcp__plugin_github_github__list_issues", "proj", 5)
        settings_path = _write_claude_settings(isolated_home, ["Bash(*)"])

        rc = cli_mod.main(["promote", "--apply"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "Added 1" in out
        assert "Backup:" in out

        data = json.loads(settings_path.read_text())
        assert "mcp__plugin_github_github__list_issues" in data["permissions"]["allow"]
        # Existing entry preserved.
        assert "Bash(*)" in data["permissions"]["allow"]
        # A backup file exists.
        backups = list((isolated_home / ".claude").glob("settings.json.gir-bak-*"))
        assert len(backups) == 1

    def test_apply_respects_min_count(
        self, isolated_home: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        td = _tallies_dir(isolated_home)
        _record(td, "mcp__x__get_thing", "proj", 4)
        settings_path = _write_claude_settings(isolated_home, [])
        cli_mod.main(["promote", "--min-count", "10", "--apply"])
        assert settings_mod_allow(settings_path) == []

    def test_requires_subcommand(self, isolated_home: Path) -> None:
        with pytest.raises(SystemExit):
            cli_mod.main([])


def settings_mod_allow(path: Path) -> list[str]:
    import gir.settings as settings_mod

    return settings_mod.load_allow(path)
