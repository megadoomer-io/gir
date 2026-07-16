"""Tests for promotion candidate selection."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gir.promote as promote_mod
import gir.tally as tally_mod

if TYPE_CHECKING:
    from pathlib import Path


def _record(config_dir: Path, tool: str, project: str, n: int) -> None:
    store = tally_mod.TallyStore()
    for _ in range(n):
        store.record(action_type="", skeleton=tool, project=project, config_dir=config_dir)


class TestCandidates:
    def test_readonly_mcp_above_threshold_is_candidate(self, tmp_path: Path) -> None:
        _record(tmp_path, "mcp__plugin_github_github__list_issues", "proj", 5)
        cands = promote_mod.candidates(allow=[], config_dir=tmp_path, min_count=3)
        assert [c.tool for c in cands] == ["mcp__plugin_github_github__list_issues"]
        assert cands[0].total_count == 5
        assert cands[0].projects == ["proj"]

    def test_write_mcp_excluded(self, tmp_path: Path) -> None:
        _record(tmp_path, "mcp__plugin_github_github__create_issue", "proj", 10)
        assert promote_mod.candidates(allow=[], config_dir=tmp_path, min_count=3) == []

    def test_bash_and_file_tools_excluded(self, tmp_path: Path) -> None:
        _record(tmp_path, "^git\\s+push\\b", "proj", 10)
        _record(tmp_path, "Read", "proj", 50)
        _record(tmp_path, "Edit", "proj", 20)
        assert promote_mod.candidates(allow=[], config_dir=tmp_path, min_count=3) == []

    def test_already_allowed_excluded(self, tmp_path: Path) -> None:
        _record(tmp_path, "mcp__x__get_thing", "proj", 5)
        cands = promote_mod.candidates(allow=["mcp__x__get_thing"], config_dir=tmp_path, min_count=3)
        assert cands == []

    def test_wildcard_covered_excluded(self, tmp_path: Path) -> None:
        _record(tmp_path, "mcp__brave-search__brave_web_search", "proj", 5)
        cands = promote_mod.candidates(allow=["mcp__brave-search__*"], config_dir=tmp_path, min_count=3)
        assert cands == []

    def test_below_min_count_excluded(self, tmp_path: Path) -> None:
        _record(tmp_path, "mcp__x__get_thing", "proj", 2)
        assert promote_mod.candidates(allow=[], config_dir=tmp_path, min_count=3) == []

    def test_below_min_projects_excluded(self, tmp_path: Path) -> None:
        _record(tmp_path, "mcp__x__get_thing", "proj", 10)
        assert promote_mod.candidates(allow=[], config_dir=tmp_path, min_count=3, min_projects=2) == []

    def test_min_projects_met_across_projects(self, tmp_path: Path) -> None:
        _record(tmp_path, "mcp__x__get_thing", "a", 2)
        _record(tmp_path, "mcp__x__get_thing", "b", 2)
        cands = promote_mod.candidates(allow=[], config_dir=tmp_path, min_count=3, min_projects=2)
        assert len(cands) == 1
        assert cands[0].total_count == 4
        assert cands[0].projects == ["a", "b"]

    def test_sorted_most_used_first(self, tmp_path: Path) -> None:
        _record(tmp_path, "mcp__x__get_small", "proj", 3)
        _record(tmp_path, "mcp__x__get_big", "proj", 20)
        cands = promote_mod.candidates(allow=[], config_dir=tmp_path, min_count=3)
        assert [c.tool for c in cands] == ["mcp__x__get_big", "mcp__x__get_small"]
