"""Tests for the approval tally tracker."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import gir.tally as tally_mod

if TYPE_CHECKING:
    from pathlib import Path


class TestTallyStore:
    def test_record_new_entry(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        entry = store.record(
            action_type="git_remote_write",
            skeleton="^gh\\s+pr\\s+review\\b",
            command="gh pr review 123 --approve",
            project="my-project",
            config_dir=tmp_path,
        )
        assert entry.count == 1
        assert entry.action_type == "git_remote_write"
        assert entry.skeleton == "^gh\\s+pr\\s+review\\b"
        assert entry.last_command == "gh pr review 123 --approve"

    def test_record_increments_count(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        store.record(
            action_type="filesystem_delete",
            skeleton="^rm\\b",
            command="rm -rf __pycache__",
            project="test-proj",
            config_dir=tmp_path,
        )
        entry = store.record(
            action_type="filesystem_delete",
            skeleton="^rm\\b",
            command="rm -rf .mypy_cache",
            project="test-proj",
            config_dir=tmp_path,
        )
        assert entry.count == 2
        assert entry.last_command == "rm -rf .mypy_cache"

    def test_record_different_skeletons_separate(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        store.record(
            action_type="filesystem_delete",
            skeleton="^rm\\b",
            project="proj",
            config_dir=tmp_path,
        )
        store.record(
            action_type="filesystem_write",
            skeleton="^touch\\b",
            project="proj",
            config_dir=tmp_path,
        )
        loaded = tally_mod.TallyStore.load("proj", config_dir=tmp_path)
        assert len(loaded.entries) == 2

    def test_load_nonexistent_returns_empty(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore.load("no-such-project", config_dir=tmp_path)
        assert store.entries == []

    def test_persistence_across_loads(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        store.record(
            action_type="git_remote_write",
            skeleton="^git\\s+push\\b",
            project="persist-test",
            config_dir=tmp_path,
        )
        loaded = tally_mod.TallyStore.load("persist-test", config_dir=tmp_path)
        assert len(loaded.entries) == 1
        assert loaded.entries[0].action_type == "git_remote_write"
        assert loaded.entries[0].count == 1

    def test_get_count(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        store.record(
            action_type="filesystem_delete",
            skeleton="^rm\\b",
            project="count-test",
            config_dir=tmp_path,
        )
        store.record(
            action_type="filesystem_delete",
            skeleton="^rm\\b",
            project="count-test",
            config_dir=tmp_path,
        )
        loaded = tally_mod.TallyStore.load("count-test", config_dir=tmp_path)
        assert loaded.get_count("filesystem_delete", "^rm\\b") == 2
        assert loaded.get_count("filesystem_delete", "^other\\b") == 0

    def test_projects_isolated(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        store.record(
            action_type="filesystem_delete",
            skeleton="^rm\\b",
            project="project-a",
            config_dir=tmp_path,
        )
        store.record(
            action_type="filesystem_delete",
            skeleton="^rm\\b",
            project="project-b",
            config_dir=tmp_path,
        )
        a = tally_mod.TallyStore.load("project-a", config_dir=tmp_path)
        b = tally_mod.TallyStore.load("project-b", config_dir=tmp_path)
        assert a.get_count("filesystem_delete", "^rm\\b") == 1
        assert b.get_count("filesystem_delete", "^rm\\b") == 1


class TestCrossProjectCount:
    def test_counts_projects_at_threshold(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        for proj in ["alpha", "beta", "gamma"]:
            for _ in range(3):
                store.record(
                    action_type="mcp_tool",
                    skeleton="^nexus\\b",
                    project=proj,
                    config_dir=tmp_path,
                )
        projects = tally_mod.TallyStore.cross_project_count("mcp_tool", 3, config_dir=tmp_path)
        assert sorted(projects) == ["alpha", "beta", "gamma"]

    def test_ignores_projects_below_threshold(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        for _ in range(3):
            store.record(action_type="mcp_tool", skeleton="^nexus\\b", project="alpha", config_dir=tmp_path)
        store.record(action_type="mcp_tool", skeleton="^nexus\\b", project="beta", config_dir=tmp_path)
        projects = tally_mod.TallyStore.cross_project_count("mcp_tool", 3, config_dir=tmp_path)
        assert projects == ["alpha"]

    def test_different_action_types_independent(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        for _ in range(3):
            store.record(action_type="mcp_tool", skeleton="^nexus\\b", project="proj-a", config_dir=tmp_path)
        for _ in range(3):
            store.record(action_type="fs_delete", skeleton="^rm\\b", project="proj-b", config_dir=tmp_path)
        assert tally_mod.TallyStore.cross_project_count("mcp_tool", 3, config_dir=tmp_path) == ["proj-a"]
        assert tally_mod.TallyStore.cross_project_count("fs_delete", 3, config_dir=tmp_path) == ["proj-b"]

    def test_empty_directory(self, tmp_path: Path) -> None:
        assert tally_mod.TallyStore.cross_project_count("anything", 3, config_dir=tmp_path) == []


class TestProjectSlug:
    def test_returns_directory_name_outside_git(self, tmp_path: Path) -> None:
        slug = tally_mod.project_slug(str(tmp_path))
        assert slug == tmp_path.name

    def test_returns_repo_name_in_git(self) -> None:
        slug = tally_mod.project_slug("/Users/mike.dougherty/src/github.com/megadoomer-io/gir")
        assert slug == "gir"


class TestProjectsWithSkeleton:
    def test_counts_projects_meeting_threshold(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        store.record(action_type="service_read", skeleton="mcp__x__get", project="a", config_dir=tmp_path)
        store.record(action_type="service_read", skeleton="mcp__x__get", project="a", config_dir=tmp_path)
        store.record(action_type="service_read", skeleton="mcp__x__get", project="b", config_dir=tmp_path)
        assert tally_mod.TallyStore.projects_with_skeleton("mcp__x__get", 2, config_dir=tmp_path) == ["a"]
        assert tally_mod.TallyStore.projects_with_skeleton("mcp__x__get", 1, config_dir=tmp_path) == ["a", "b"]

    def test_sums_across_action_types(self, tmp_path: Path) -> None:
        # Same skeleton recorded under two action types in one project must sum.
        store = tally_mod.TallyStore()
        store.record(action_type="unknown", skeleton="mcp__x__get", project="a", config_dir=tmp_path)
        store.record(action_type="service_read", skeleton="mcp__x__get", project="a", config_dir=tmp_path)
        assert tally_mod.TallyStore.projects_with_skeleton("mcp__x__get", 2, config_dir=tmp_path) == ["a"]

    def test_ignores_other_skeletons(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        store.record(action_type="service_read", skeleton="mcp__y__list", project="a", config_dir=tmp_path)
        assert tally_mod.TallyStore.projects_with_skeleton("mcp__x__get", 1, config_dir=tmp_path) == []

    def test_empty_directory(self, tmp_path: Path) -> None:
        assert tally_mod.TallyStore.projects_with_skeleton("mcp__x__get", 1, config_dir=tmp_path) == []


class TestConcurrentRecording:
    def test_no_lost_updates_under_threads(self, tmp_path: Path) -> None:
        # The whole point of the v0.4.0 recorder: it fires on every parallel
        # tool call. Without the lock + atomic write, torn reads reset the
        # tally and counts vanish. With them, every record survives.
        threads_n, per_thread = 8, 40

        def worker() -> None:
            store = tally_mod.TallyStore()
            for _ in range(per_thread):
                store.record(
                    action_type="service_read",
                    skeleton="mcp__x__get",
                    project="proj",
                    config_dir=tmp_path,
                )

        threads = [threading.Thread(target=worker) for _ in range(threads_n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        loaded = tally_mod.TallyStore.load("proj", config_dir=tmp_path)
        assert loaded.get_count("service_read", "mcp__x__get") == threads_n * per_thread

    def test_lock_file_not_seen_as_a_project(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        store.record(action_type="service_read", skeleton="mcp__x__get", project="proj", config_dir=tmp_path)
        # The lock file must not be aggregated as a project tally.
        stats = tally_mod.aggregate_skeletons(config_dir=tmp_path)
        assert len(stats) == 1
        assert tally_mod.TallyStore.projects_with_skeleton("mcp__x__get", 1, config_dir=tmp_path) == ["proj"]


class TestAggregateSkeletons:
    def test_rolls_up_counts_and_projects(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        # record() keeps the most recent command per project; "long command here"
        # is recorded last for project a so it is the stored sample there.
        store.record(action_type="service_read", skeleton="mcp__x__get", command="c", project="a",
                     config_dir=tmp_path)
        store.record(action_type="service_read", skeleton="mcp__x__get", command="long command here",
                     project="a", config_dir=tmp_path)
        store.record(action_type="service_read", skeleton="mcp__x__get", command="c", project="b",
                     config_dir=tmp_path)
        store.record(action_type="service_read", skeleton="mcp__y__list", command="c", project="a",
                     config_dir=tmp_path)
        stats = tally_mod.aggregate_skeletons(config_dir=tmp_path)
        by_skel = {s.skeleton: s for s in stats}
        assert by_skel["mcp__x__get"].total_count == 3
        assert sorted(by_skel["mcp__x__get"].projects) == ["a", "b"]
        # Longest per-project sample kept for display.
        assert by_skel["mcp__x__get"].last_command == "long command here"
        assert by_skel["mcp__y__list"].total_count == 1

    def test_sorted_by_total_desc(self, tmp_path: Path) -> None:
        store = tally_mod.TallyStore()
        for _ in range(3):
            store.record(action_type="service_read", skeleton="mcp__big__get", project="a", config_dir=tmp_path)
        store.record(action_type="service_read", skeleton="mcp__small__get", project="a", config_dir=tmp_path)
        stats = tally_mod.aggregate_skeletons(config_dir=tmp_path)
        assert stats[0].skeleton == "mcp__big__get"

    def test_empty_directory(self, tmp_path: Path) -> None:
        assert tally_mod.aggregate_skeletons(config_dir=tmp_path) == []
