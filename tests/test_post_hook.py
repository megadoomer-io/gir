"""Integration tests for gir-post-hook.py (PostToolUse recorder).

The recorder is ungated: it records every tool call as usage frequency, with
no dependency on any external log. These tests exercise the real script as a
subprocess, exactly as Claude Code invokes it.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import gir.tally as tally_mod

HOOK_SCRIPT = str(Path(__file__).parent.parent / "gir-post-hook.py")
REPO_ROOT = str(Path(__file__).parent.parent)
# The hook keys tallies by git-repo name; resolve it dynamically so the tests
# pass whether run from the main checkout ("gir") or a worktree.
PROJECT = tally_mod.project_slug(REPO_ROOT)


def _run_hook(payload: dict[str, object], home: Path) -> tuple[str, str, int]:
    import os

    env = os.environ.copy()
    env["HOME"] = str(home)
    env["XDG_CONFIG_HOME"] = str(home / ".config")
    result = subprocess.run(
        [sys.executable, HOOK_SCRIPT],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=10,
        env=env,
    )
    return result.stdout.strip(), result.stderr.strip(), result.returncode


def _load(home: Path, project: str) -> tally_mod.TallyStore:
    return tally_mod.TallyStore.load(project, config_dir=home / ".config" / "gir" / "tallies")


class TestRecording:
    def test_bash_call_recorded_ungated(self, isolated_home: Path) -> None:
        # No nah.log, no prior state -- the call is still recorded.
        payload = {"tool_name": "Bash", "tool_input": {"command": "git push origin main"}, "cwd": REPO_ROOT}
        stdout, _stderr, rc = _run_hook(payload, isolated_home)
        assert rc == 0
        assert stdout == ""  # recorder is silent
        store = _load(isolated_home, PROJECT)
        assert store.get_count("", "^git\\s+push\\b") == 1

    def test_mcp_read_tool_classified_service_read(self, isolated_home: Path) -> None:
        payload = {
            "tool_name": "mcp__plugin_github_github__list_issues",
            "tool_input": {},
            "cwd": REPO_ROOT,
        }
        _run_hook(payload, isolated_home)
        store = _load(isolated_home, PROJECT)
        assert store.get_count("service_read", "mcp__plugin_github_github__list_issues") == 1

    def test_mcp_write_tool_classified_service_write(self, isolated_home: Path) -> None:
        payload = {
            "tool_name": "mcp__plugin_github_github__create_issue",
            "tool_input": {},
            "cwd": REPO_ROOT,
        }
        _run_hook(payload, isolated_home)
        store = _load(isolated_home, PROJECT)
        assert store.get_count("service_write", "mcp__plugin_github_github__create_issue") == 1

    def test_edit_recorded_by_tool_name_not_path(self, isolated_home: Path) -> None:
        payload = {"tool_name": "Edit", "tool_input": {"file_path": "/some/deep/path.py"}, "cwd": REPO_ROOT}
        _run_hook(payload, isolated_home)
        store = _load(isolated_home, PROJECT)
        assert store.get_count("", "Edit") == 1
        # The per-file path must NOT become a skeleton.
        assert all(e.skeleton != "/some/deep/path.py" for e in store.entries)

    def test_repeated_calls_increment(self, isolated_home: Path) -> None:
        payload = {"tool_name": "Bash", "tool_input": {"command": "git status"}, "cwd": REPO_ROOT}
        _run_hook(payload, isolated_home)
        _run_hook(payload, isolated_home)
        store = _load(isolated_home, PROJECT)
        assert store.get_count("", "^git\\s+status\\b") == 2

    def test_writes_decision_log(self, isolated_home: Path) -> None:
        payload = {"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": REPO_ROOT}
        _run_hook(payload, isolated_home)
        log_path = isolated_home / ".config" / "gir" / "decisions.jsonl"
        assert log_path.exists()
        entry = json.loads(log_path.read_text().strip().splitlines()[-1])
        assert entry["decision"] == "recorded"
        assert entry["rule"].startswith("post:")


class TestEdgeCases:
    def test_malformed_stdin_no_crash(self, isolated_home: Path) -> None:
        import os

        env = os.environ.copy()
        env["HOME"] = str(isolated_home)
        env["XDG_CONFIG_HOME"] = str(isolated_home / ".config")
        result = subprocess.run(
            [sys.executable, HOOK_SCRIPT],
            input="not json{{{",
            capture_output=True,
            text=True,
            timeout=10,
            env=env,
        )
        assert result.returncode == 0
        assert result.stdout.strip() == ""

    def test_empty_tool_name_records_nothing(self, isolated_home: Path) -> None:
        payload = {"tool_input": {"command": "git status"}, "cwd": REPO_ROOT}
        _run_hook(payload, isolated_home)
        store = _load(isolated_home, PROJECT)
        assert store.entries == []

    def test_missing_tool_input_no_crash(self, isolated_home: Path) -> None:
        payload = {"tool_name": "Read", "cwd": REPO_ROOT}
        _stdout, _stderr, rc = _run_hook(payload, isolated_home)
        assert rc == 0
        store = _load(isolated_home, PROJECT)
        assert store.get_count("", "Read") == 1
