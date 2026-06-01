"""Tests for the cleanup module."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

import gir.cleanup as cleanup_mod

if TYPE_CHECKING:
    from pathlib import Path


def _write_learned(tmp_path: Path, filename: str, approvals: list[dict[str, object]]) -> None:
    path = tmp_path / filename
    path.write_text(json.dumps({"approvals": approvals}))


def _read_patterns(tmp_path: Path, filename: str) -> list[str]:
    data = json.loads((tmp_path / filename).read_text())
    return [a["pattern"] for a in data["approvals"]]


def _read_approvals(tmp_path: Path, filename: str) -> list[dict[str, object]]:
    data = json.loads((tmp_path / filename).read_text())
    return data["approvals"]


class TestIsBroken:
    def test_newline_in_pattern(self) -> None:
        assert cleanup_mod._is_broken("^true\\)\n\\[\\b")

    def test_normal_pattern(self) -> None:
        assert not cleanup_mod._is_broken(r"^git\s+commit\b")

    def test_escaped_n_is_not_newline(self) -> None:
        assert not cleanup_mod._is_broken(r"^n\b")


class TestExtractSkeletonCommand:
    def test_simple_skeleton(self) -> None:
        assert cleanup_mod._extract_skeleton_command(r"^git\s+commit\b") == "git"

    def test_single_command(self) -> None:
        assert cleanup_mod._extract_skeleton_command(r"^grep\b") == "grep"

    def test_escaped_command(self) -> None:
        assert cleanup_mod._extract_skeleton_command(r"^apt\-get\b") == "apt-get"

    def test_non_skeleton(self) -> None:
        assert cleanup_mod._extract_skeleton_command(re.escape("git push")) is None


class TestIsNoise:
    def test_shell_keyword_then(self) -> None:
        assert cleanup_mod._is_noise(r"^then\b")

    def test_shell_comment(self) -> None:
        assert cleanup_mod._is_noise(r"^\#\b")

    def test_null_keyword(self) -> None:
        assert cleanup_mod._is_noise(r"^null\b")

    def test_bracket_keyword(self) -> None:
        assert cleanup_mod._is_noise(r"^\[\b")

    def test_real_command_git(self) -> None:
        assert not cleanup_mod._is_noise(r"^git\s+commit\b")

    def test_real_command_grep(self) -> None:
        assert not cleanup_mod._is_noise(r"^grep\b")

    def test_real_command_echo(self) -> None:
        assert not cleanup_mod._is_noise(r"^echo\b")

    def test_non_skeleton_not_noise(self) -> None:
        assert not cleanup_mod._is_noise(re.escape("then do something"))

    def test_real_command_kubectl(self) -> None:
        assert not cleanup_mod._is_noise(r"^kubectl\s+get\s+pods\b")


class TestIsSubsumed:
    def test_exact_match_covered_by_skeleton(self) -> None:
        exact = re.escape("git push origin main")
        skeletons = [r"^git\s+push\b"]
        assert cleanup_mod._is_subsumed(exact, skeletons)

    def test_exact_match_not_covered(self) -> None:
        exact = re.escape("git push origin main")
        skeletons = [r"^git\s+commit\b"]
        assert not cleanup_mod._is_subsumed(exact, skeletons)

    def test_skeleton_not_subsumed(self) -> None:
        assert not cleanup_mod._is_subsumed(r"^git\s+push\b", [r"^git\s+push\b"])

    def test_empty_skeletons_list(self) -> None:
        exact = re.escape("git push origin main")
        assert not cleanup_mod._is_subsumed(exact, [])


class TestCleanup:
    def test_removes_broken_multiline(self, tmp_path: Path) -> None:
        _write_learned(tmp_path, "test.json", [
            {"tool": "Bash", "pattern": "^true\\)\n\\[\\b", "scope": "test",
             "source": "user-approved", "count": 1},
            {"tool": "Bash", "pattern": r"^git\s+status\b", "scope": "test",
             "source": "re-learned", "count": 3},
        ])
        stats = cleanup_mod.cleanup(config_dir=tmp_path)
        assert stats.removed_broken == 1
        patterns = _read_patterns(tmp_path, "test.json")
        assert r"^git\s+status\b" in patterns
        assert len(patterns) == 1

    def test_removes_noise_patterns(self, tmp_path: Path) -> None:
        _write_learned(tmp_path, "test.json", [
            {"tool": "Bash", "pattern": r"^then\b", "scope": "test",
             "source": "user-approved", "count": 5},
            {"tool": "Bash", "pattern": r"^\#\b", "scope": "test",
             "source": "user-approved", "count": 3},
            {"tool": "Bash", "pattern": r"^git\s+add\b", "scope": "test",
             "source": "user-approved", "count": 2},
        ])
        stats = cleanup_mod.cleanup(config_dir=tmp_path)
        assert stats.removed_noise == 2
        patterns = _read_patterns(tmp_path, "test.json")
        assert patterns == [r"^git\s+add\b"]

    def test_removes_subsumed_exact_matches(self, tmp_path: Path) -> None:
        _write_learned(tmp_path, "test.json", [
            {"tool": "Bash", "pattern": re.escape("git push origin main"), "scope": "test",
             "source": "user-approved", "count": 1},
            {"tool": "Bash", "pattern": re.escape("git push origin develop"), "scope": "test",
             "source": "user-approved", "count": 1},
            {"tool": "Bash", "pattern": r"^git\s+push\b", "scope": "test",
             "source": "re-learned", "count": 5},
        ])
        stats = cleanup_mod.cleanup(config_dir=tmp_path)
        assert stats.removed_subsumed == 2
        patterns = _read_patterns(tmp_path, "test.json")
        assert patterns == [r"^git\s+push\b"]

    def test_preserves_skeletons(self, tmp_path: Path) -> None:
        _write_learned(tmp_path, "test.json", [
            {"tool": "Bash", "pattern": r"^git\s+commit\b", "scope": "test",
             "source": "re-learned", "count": 3},
            {"tool": "Bash", "pattern": r"^kubectl\s+get\s+pods\b", "scope": "test",
             "source": "user-approved", "count": 7},
        ])
        stats = cleanup_mod.cleanup(config_dir=tmp_path)
        assert stats.removed_broken == 0
        assert stats.removed_noise == 0
        assert stats.removed_subsumed == 0
        patterns = _read_patterns(tmp_path, "test.json")
        assert len(patterns) == 2

    def test_preserves_non_bash_patterns(self, tmp_path: Path) -> None:
        _write_learned(tmp_path, "test.json", [
            {"tool": "Edit", "pattern": re.escape("/path/to/file.py"), "scope": "test",
             "source": "user-approved", "count": 2},
            {"tool": "Write", "pattern": re.escape("/other/file.txt"), "scope": "test",
             "source": "user-approved", "count": 1},
        ])
        stats = cleanup_mod.cleanup(config_dir=tmp_path)
        assert stats.total_before == 2
        assert stats.total_after == 2
        assert stats.removed_broken == 0

    def test_preserves_exact_match_without_covering_skeleton(self, tmp_path: Path) -> None:
        _write_learned(tmp_path, "test.json", [
            {"tool": "Bash", "pattern": re.escape("some-rare-tool --flag"), "scope": "test",
             "source": "user-approved", "count": 1},
        ])
        stats = cleanup_mod.cleanup(config_dir=tmp_path)
        assert stats.removed_subsumed == 0
        patterns = _read_patterns(tmp_path, "test.json")
        assert len(patterns) == 1

    def test_preserves_metadata_on_survivors(self, tmp_path: Path) -> None:
        _write_learned(tmp_path, "test.json", [
            {"tool": "Bash", "pattern": r"^git\s+push\b", "scope": "my-project",
             "source": "re-learned", "count": 42},
        ])
        cleanup_mod.cleanup(config_dir=tmp_path)
        approvals = _read_approvals(tmp_path, "test.json")
        assert len(approvals) == 1
        assert approvals[0]["count"] == 42
        assert approvals[0]["source"] == "re-learned"
        assert approvals[0]["scope"] == "my-project"

    def test_stats_accuracy(self, tmp_path: Path) -> None:
        _write_learned(tmp_path, "test.json", [
            {"tool": "Bash", "pattern": "broken\nline", "scope": "t", "source": "user-approved", "count": 1},
            {"tool": "Bash", "pattern": r"^then\b", "scope": "t", "source": "user-approved", "count": 1},
            {"tool": "Bash", "pattern": re.escape("git add ."), "scope": "t", "source": "user-approved", "count": 1},
            {"tool": "Bash", "pattern": r"^git\s+add\b", "scope": "t", "source": "re-learned", "count": 1},
            {"tool": "Edit", "pattern": re.escape("/file.py"), "scope": "t", "source": "user-approved", "count": 1},
        ])
        stats = cleanup_mod.cleanup(config_dir=tmp_path)
        assert stats.files_processed == 1
        assert stats.total_before == 5
        assert stats.removed_broken == 1
        assert stats.removed_noise == 1
        assert stats.removed_subsumed == 1
        assert stats.total_after == 2

    def test_empty_file(self, tmp_path: Path) -> None:
        _write_learned(tmp_path, "test.json", [])
        stats = cleanup_mod.cleanup(config_dir=tmp_path)
        assert stats.files_processed == 1
        assert stats.total_before == 0
        assert stats.total_after == 0

    def test_empty_directory(self, tmp_path: Path) -> None:
        stats = cleanup_mod.cleanup(config_dir=tmp_path)
        assert stats.files_processed == 0

    def test_idempotent(self, tmp_path: Path) -> None:
        _write_learned(tmp_path, "test.json", [
            {"tool": "Bash", "pattern": "multi\nline", "scope": "t", "source": "user-approved", "count": 1},
            {"tool": "Bash", "pattern": r"^then\b", "scope": "t", "source": "user-approved", "count": 1},
            {"tool": "Bash", "pattern": re.escape("git status"), "scope": "t", "source": "user-approved", "count": 1},
            {"tool": "Bash", "pattern": r"^git\s+status\b", "scope": "t", "source": "re-learned", "count": 1},
        ])
        stats1 = cleanup_mod.cleanup(config_dir=tmp_path)
        removed1 = stats1.removed_broken + stats1.removed_noise + stats1.removed_subsumed
        assert removed1 == 3

        stats2 = cleanup_mod.cleanup(config_dir=tmp_path)
        removed2 = stats2.removed_broken + stats2.removed_noise + stats2.removed_subsumed
        assert removed2 == 0
        assert stats2.total_before == stats2.total_after

    def test_multiple_files(self, tmp_path: Path) -> None:
        _write_learned(tmp_path, "project-a.json", [
            {"tool": "Bash", "pattern": r"^then\b", "scope": "a", "source": "user-approved", "count": 1},
            {"tool": "Bash", "pattern": r"^git\s+add\b", "scope": "a", "source": "re-learned", "count": 1},
        ])
        _write_learned(tmp_path, "project-b.json", [
            {"tool": "Bash", "pattern": "broken\nfrag", "scope": "b", "source": "user-approved", "count": 1},
            {"tool": "Bash", "pattern": r"^npm\s+test\b", "scope": "b", "source": "re-learned", "count": 1},
        ])
        stats = cleanup_mod.cleanup(config_dir=tmp_path)
        assert stats.files_processed == 2
        assert stats.removed_noise == 1
        assert stats.removed_broken == 1
        assert stats.total_after == 2

    def test_compound_exact_match_subsumed(self, tmp_path: Path) -> None:
        """A compound exact match like 'cd ~/proj && git add file' is subsumed
        if any skeleton matches the un-escaped string."""
        _write_learned(tmp_path, "test.json", [
            {"tool": "Bash", "pattern": re.escape("cd ~/proj && git add file.txt"),
             "scope": "t", "source": "user-approved", "count": 1},
            {"tool": "Bash", "pattern": r"^cd\b", "scope": "t", "source": "re-learned", "count": 1},
        ])
        stats = cleanup_mod.cleanup(config_dir=tmp_path)
        assert stats.removed_subsumed == 1

    def test_details_populated(self, tmp_path: Path) -> None:
        _write_learned(tmp_path, "test.json", [
            {"tool": "Bash", "pattern": "multi\nline", "scope": "t", "source": "user-approved", "count": 1},
            {"tool": "Bash", "pattern": r"^null\b", "scope": "t", "source": "user-approved", "count": 1},
        ])
        stats = cleanup_mod.cleanup(config_dir=tmp_path)
        assert len(stats.details) == 2
        assert any("broken" in d for d in stats.details)
        assert any("noise" in d for d in stats.details)
