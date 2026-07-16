"""Tests for GIR PreToolUse prompt enrichment."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import gir.enrich as enrich_mod

if TYPE_CHECKING:
    from pathlib import Path


def _write_tally(config_dir: Path, project: str, entries: list[dict[str, object]]) -> None:
    tally_dir = config_dir / "tallies"
    tally_dir.mkdir(parents=True, exist_ok=True)
    path = tally_dir / f"{project}.json"
    path.write_text(json.dumps({"entries": entries}))


def _write_settings(config_dir: Path, allow: list[str]) -> Path:
    path = config_dir / "settings.json"
    path.write_text(json.dumps({"permissions": {"allow": allow}}))
    return path


class TestEnrich:
    def test_no_tally_file_returns_none(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        result = enrich_mod.enrich("no-project", "^git\\s+status\\b", config_dir=config_dir / "tallies")
        assert result is None

    def test_empty_tally_returns_none(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [])
        result = enrich_mod.enrich("my-project", "^git\\s+status\\b", config_dir=config_dir / "tallies")
        assert result is None

    def test_no_matching_skeleton_returns_none(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {"action_type": "git_safe", "skeleton": "^git\\s+log\\b", "count": 10, "last_command": "git log"},
        ])
        result = enrich_mod.enrich("my-project", "^git\\s+status\\b", config_dir=config_dir / "tallies")
        assert result is None

    def test_one_use_seen_before(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {"action_type": "git_safe", "skeleton": "^git\\s+status\\b", "count": 1, "last_command": "git status"},
        ])
        result = enrich_mod.enrich("my-project", "^git\\s+status\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "seen before" in result
        assert "used 1x" in result

    def test_two_uses_seen_before(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {"action_type": "git_safe", "skeleton": "^git\\s+push\\b", "count": 2, "last_command": "git push"},
        ])
        result = enrich_mod.enrich("my-project", "^git\\s+push\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "seen before" in result
        assert "used 2x" in result

    def test_three_uses_familiar(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {"action_type": "git_remote_write", "skeleton": "^gh\\s+pr\\s+create\\b", "count": 3,
             "last_command": "gh pr create"},
        ])
        result = enrich_mod.enrich("my-project", "^gh\\s+pr\\s+create\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "familiar" in result
        assert "used 3x" in result

    def test_five_uses_routine(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {"action_type": "git_remote_write", "skeleton": "^git\\s+push\\b", "count": 5, "last_command": "git push"},
        ])
        result = enrich_mod.enrich("my-project", "^git\\s+push\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "routine" in result
        assert "used 5x" in result

    def test_cross_project_count_by_skeleton(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        for proj, n in [("project-a", 5), ("project-b", 3), ("project-c", 1)]:
            _write_tally(config_dir, proj, [
                {"action_type": "git_remote_write", "skeleton": "^git\\s+push\\b", "count": n,
                 "last_command": "git push"},
            ])
        result = enrich_mod.enrich("project-a", "^git\\s+push\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "2 other projects" in result

    def test_other_projects_only_counts_same_skeleton(self, isolated_home: Path) -> None:
        # A different skeleton in another project must NOT inflate the count,
        # even if it shares an action_type (the old cross_project_count bug).
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "project-a", [
            {"action_type": "service_read", "skeleton": "mcp__x__get", "count": 5, "last_command": ""},
        ])
        _write_tally(config_dir, "project-b", [
            {"action_type": "service_read", "skeleton": "mcp__y__list", "count": 5, "last_command": ""},
        ])
        result = enrich_mod.enrich("project-a", "mcp__x__get", config_dir=config_dir / "tallies")
        assert result is not None
        assert "other project" not in result

    def test_one_other_project_singular(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        for proj, n in [("project-a", 5), ("project-b", 1)]:
            _write_tally(config_dir, proj, [
                {"action_type": "git_remote_write", "skeleton": "^git\\s+push\\b", "count": n,
                 "last_command": "git push"},
            ])
        result = enrich_mod.enrich("project-a", "^git\\s+push\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "1 other project" in result
        assert "1 other projects" not in result

    def test_multiple_action_types_sums_counts(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {"action_type": "git_safe", "skeleton": "^git\\s+status\\b", "count": 3, "last_command": "git status"},
            {"action_type": "filesystem_read", "skeleton": "^git\\s+status\\b", "count": 2,
             "last_command": "git status"},
        ])
        result = enrich_mod.enrich("my-project", "^git\\s+status\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "used 5x" in result
        assert "routine" in result

    def test_corrupted_tally_file_returns_none(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        tally_dir = config_dir / "tallies"
        tally_dir.mkdir(parents=True, exist_ok=True)
        (tally_dir / "bad-project.json").write_text("not json{{{")
        result = enrich_mod.enrich("bad-project", "^git\\s+status\\b", config_dir=tally_dir)
        assert result is None


class TestPromoteHint:
    def test_readonly_mcp_not_allowed_gets_hint(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "proj", [
            {"action_type": "service_read", "skeleton": "mcp__x__list_things", "count": 5, "last_command": ""},
        ])
        settings_path = _write_settings(config_dir, ["Bash(*)"])
        result = enrich_mod.enrich(
            "proj", "mcp__x__list_things", config_dir=config_dir / "tallies", settings_path=settings_path,
        )
        assert result is not None
        assert "not in allow (gir promote)" in result

    def test_readonly_mcp_already_allowed_no_hint(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "proj", [
            {"action_type": "service_read", "skeleton": "mcp__x__list_things", "count": 5, "last_command": ""},
        ])
        settings_path = _write_settings(config_dir, ["mcp__x__list_things"])
        result = enrich_mod.enrich(
            "proj", "mcp__x__list_things", config_dir=config_dir / "tallies", settings_path=settings_path,
        )
        assert result is not None
        assert "gir promote" not in result

    def test_wildcard_allowed_no_hint(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "proj", [
            {"action_type": "service_read", "skeleton": "mcp__brave-search__search", "count": 5, "last_command": ""},
        ])
        settings_path = _write_settings(config_dir, ["mcp__brave-search__*"])
        result = enrich_mod.enrich(
            "proj", "mcp__brave-search__search", config_dir=config_dir / "tallies", settings_path=settings_path,
        )
        assert result is not None
        assert "gir promote" not in result

    def test_write_mcp_no_hint(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "proj", [
            {"action_type": "service_write", "skeleton": "mcp__x__create_thing", "count": 5, "last_command": ""},
        ])
        settings_path = _write_settings(config_dir, [])
        result = enrich_mod.enrich(
            "proj", "mcp__x__create_thing", config_dir=config_dir / "tallies", settings_path=settings_path,
        )
        assert result is not None
        assert "gir promote" not in result

    def test_bash_no_hint(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "proj", [
            {"action_type": "", "skeleton": "^git\\s+push\\b", "count": 5, "last_command": "git push"},
        ])
        settings_path = _write_settings(config_dir, [])
        result = enrich_mod.enrich(
            "proj", "^git\\s+push\\b", config_dir=config_dir / "tallies", settings_path=settings_path,
        )
        assert result is not None
        assert "gir promote" not in result


class TestFormatMessage:
    def test_routine_no_cross(self) -> None:
        msg = enrich_mod._format_message(10, 0)
        assert msg == "GIR: routine — used 10x in this project"

    def test_familiar_with_cross(self) -> None:
        msg = enrich_mod._format_message(3, 2)
        assert msg == "GIR: familiar — used 3x in this project, 2 other projects"

    def test_seen_before_singular_cross(self) -> None:
        msg = enrich_mod._format_message(1, 1)
        assert msg == "GIR: seen before — used 1x in this project, 1 other project"

    def test_promote_hint_appended(self) -> None:
        msg = enrich_mod._format_message(5, 0, promote_hint=True)
        assert msg == "GIR: routine — used 5x in this project · not in allow (gir promote)"
