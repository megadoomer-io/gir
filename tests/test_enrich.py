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

    def test_one_approval_seen_before(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {"action_type": "git_safe", "skeleton": "^git\\s+status\\b", "count": 1, "last_command": "git status"},
        ])
        result = enrich_mod.enrich("my-project", "^git\\s+status\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "seen before" in result
        assert "approved 1x" in result

    def test_two_approvals_seen_before(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {"action_type": "git_safe", "skeleton": "^git\\s+push\\b", "count": 2, "last_command": "git push"},
        ])
        result = enrich_mod.enrich("my-project", "^git\\s+push\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "seen before" in result
        assert "approved 2x" in result

    def test_three_approvals_familiar(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {
                "action_type": "git_remote_write",
                "skeleton": "^gh\\s+pr\\s+create\\b",
                "count": 3,
                "last_command": "gh pr create",
            },
        ])
        result = enrich_mod.enrich("my-project", "^gh\\s+pr\\s+create\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "familiar" in result
        assert "approved 3x" in result

    def test_four_approvals_familiar(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {
                "action_type": "git_remote_write",
                "skeleton": "^gh\\s+pr\\s+create\\b",
                "count": 4,
                "last_command": "gh pr create",
            },
        ])
        result = enrich_mod.enrich("my-project", "^gh\\s+pr\\s+create\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "familiar" in result

    def test_five_approvals_routine(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {"action_type": "git_remote_write", "skeleton": "^git\\s+push\\b", "count": 5, "last_command": "git push"},
        ])
        result = enrich_mod.enrich("my-project", "^git\\s+push\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "routine" in result
        assert "approved 5x" in result

    def test_twelve_approvals_routine(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {"action_type": "git_remote_write", "skeleton": "^git\\s+push\\b", "count": 12, "last_command": "git push"},
        ])
        result = enrich_mod.enrich("my-project", "^git\\s+push\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "routine" in result
        assert "approved 12x" in result

    def test_cross_project_count_included(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "project-a", [
            {"action_type": "git_remote_write", "skeleton": "^git\\s+push\\b", "count": 5, "last_command": "git push"},
        ])
        _write_tally(config_dir, "project-b", [
            {"action_type": "git_remote_write", "skeleton": "^git\\s+push\\b", "count": 3, "last_command": "git push"},
        ])
        _write_tally(config_dir, "project-c", [
            {"action_type": "git_remote_write", "skeleton": "^git\\s+push\\b", "count": 1, "last_command": "git push"},
        ])
        result = enrich_mod.enrich("project-a", "^git\\s+push\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "routine" in result
        assert "2 other projects" in result

    def test_one_other_project_singular(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "project-a", [
            {"action_type": "git_remote_write", "skeleton": "^git\\s+push\\b", "count": 5, "last_command": "git push"},
        ])
        _write_tally(config_dir, "project-b", [
            {"action_type": "git_remote_write", "skeleton": "^git\\s+push\\b", "count": 1, "last_command": "git push"},
        ])
        result = enrich_mod.enrich("project-a", "^git\\s+push\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "1 other project" in result
        assert "projects" not in result.split("1 other project")[1] if "1 other project" in result else True

    def test_no_cross_project_omits_suffix(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "solo-project", [
            {"action_type": "filesystem_write", "skeleton": "^rm\\b", "count": 3, "last_command": "rm foo"},
        ])
        result = enrich_mod.enrich("solo-project", "^rm\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "other project" not in result

    def test_multiple_action_types_sums_counts(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {"action_type": "git_safe", "skeleton": "^git\\s+status\\b", "count": 3, "last_command": "git status"},
            {
                "action_type": "filesystem_read",
                "skeleton": "^git\\s+status\\b",
                "count": 2,
                "last_command": "git status",
            },
        ])
        result = enrich_mod.enrich("my-project", "^git\\s+status\\b", config_dir=config_dir / "tallies")
        assert result is not None
        assert "approved 5x" in result
        assert "routine" in result

    def test_mcp_tool_name_as_skeleton(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, "my-project", [
            {
                "action_type": "service_read",
                "skeleton": "mcp__plugin_github_github__list_issues",
                "count": 7,
                "last_command": "",
            },
        ])
        result = enrich_mod.enrich(
            "my-project", "mcp__plugin_github_github__list_issues", config_dir=config_dir / "tallies",
        )
        assert result is not None
        assert "routine" in result

    def test_corrupted_tally_file_returns_none(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        tally_dir = config_dir / "tallies"
        tally_dir.mkdir(parents=True, exist_ok=True)
        (tally_dir / "bad-project.json").write_text("not json{{{")
        result = enrich_mod.enrich("bad-project", "^git\\s+status\\b", config_dir=tally_dir)
        assert result is None


class TestFormatMessage:
    def test_routine_no_cross(self) -> None:
        msg = enrich_mod._format_message(10, 0)
        assert msg == "GIR: routine — approved 10x in this project"

    def test_familiar_with_cross(self) -> None:
        msg = enrich_mod._format_message(3, 2)
        assert msg == "GIR: familiar — approved 3x in this project, 2 other projects"

    def test_seen_before_singular_cross(self) -> None:
        msg = enrich_mod._format_message(1, 1)
        assert msg == "GIR: seen before — approved 1x in this project, 1 other project"
