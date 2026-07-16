"""Integration tests for gir-pre-hook.py (PreToolUse enrichment)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import gir.tally as tally_mod

HOOK_SCRIPT = str(Path(__file__).parent.parent / "gir-pre-hook.py")
REPO_ROOT = str(Path(__file__).parent.parent)
# The hook keys tallies by git-repo name; resolve it dynamically so the tests
# pass whether run from the main checkout ("gir") or a worktree.
PROJECT = tally_mod.project_slug(REPO_ROOT)


def _run_hook(
    payload: dict[str, object],
    env_override: dict[str, str] | None = None,
) -> tuple[str, str, int]:
    """Run the pre-hook script with JSON payload on stdin."""
    import os

    env = os.environ.copy()
    if env_override:
        env.update(env_override)

    result = subprocess.run(
        [sys.executable, HOOK_SCRIPT],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=5,
        env=env,
    )
    return result.stdout.strip(), result.stderr.strip(), result.returncode


def _write_tally(config_dir: Path, project: str, entries: list[dict[str, object]]) -> None:
    tally_dir = config_dir / "tallies"
    tally_dir.mkdir(parents=True, exist_ok=True)
    path = tally_dir / f"{project}.json"
    path.write_text(json.dumps({"entries": entries}))


class TestPreHookBashTool:
    def test_known_tally_returns_enrichment(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, PROJECT, [
            {"action_type": "git_safe", "skeleton": "^git\\s+status\\b", "count": 7, "last_command": "git status"},
        ])
        payload = {
            "tool_name": "Bash",
            "tool_input": {"command": "git status"},
            "cwd": str(Path(__file__).parent.parent),
        }
        stdout, _stderr, rc = _run_hook(
            payload,
            env_override={
                "HOME": str(isolated_home),
                "XDG_CONFIG_HOME": str(isolated_home / ".config"),
            },
        )
        assert rc == 0
        assert stdout
        data = json.loads(stdout)
        ctx = data["hookSpecificOutput"]["additionalContext"]
        assert "routine" in ctx
        assert "used 7x" in ctx

    def test_no_tally_returns_empty(self, isolated_home: Path) -> None:
        payload = {
            "tool_name": "Bash",
            "tool_input": {"command": "some-unknown-command"},
            "cwd": str(Path(__file__).parent.parent),
        }
        stdout, _stderr, rc = _run_hook(
            payload,
            env_override={
                "HOME": str(isolated_home),
                "XDG_CONFIG_HOME": str(isolated_home / ".config"),
            },
        )
        assert rc == 0
        assert stdout == ""


class TestPreHookEditTool:
    def test_edit_with_tally_returns_enrichment(self, isolated_home: Path) -> None:
        # Edit/Write key on the tool name now (mirrors the recorder), not the path.
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, PROJECT, [
            {"action_type": "", "skeleton": "Edit", "count": 3, "last_command": ""},
        ])
        payload = {
            "tool_name": "Edit",
            "tool_input": {"file_path": "/tmp/test.py"},
            "cwd": str(Path(__file__).parent.parent),
        }
        stdout, _stderr, rc = _run_hook(
            payload,
            env_override={
                "HOME": str(isolated_home),
                "XDG_CONFIG_HOME": str(isolated_home / ".config"),
            },
        )
        assert rc == 0
        assert stdout
        data = json.loads(stdout)
        assert "familiar" in data["hookSpecificOutput"]["additionalContext"]


class TestPreHookMcpTool:
    def test_mcp_tool_with_tally(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, PROJECT, [
            {
                "action_type": "service_read",
                "skeleton": "mcp__plugin_github_github__list_issues",
                "count": 10,
                "last_command": "",
            },
        ])
        payload = {
            "tool_name": "mcp__plugin_github_github__list_issues",
            "tool_input": {},
            "cwd": str(Path(__file__).parent.parent),
        }
        stdout, _stderr, rc = _run_hook(
            payload,
            env_override={
                "HOME": str(isolated_home),
                "XDG_CONFIG_HOME": str(isolated_home / ".config"),
            },
        )
        assert rc == 0
        assert stdout
        data = json.loads(stdout)
        assert "routine" in data["hookSpecificOutput"]["additionalContext"]


class TestPreHookEdgeCases:
    def test_malformed_stdin_no_crash(self, isolated_home: Path) -> None:
        import os

        env = os.environ.copy()
        env["HOME"] = str(isolated_home)
        env["XDG_CONFIG_HOME"] = str(isolated_home / ".config")

        result = subprocess.run(
            [sys.executable, HOOK_SCRIPT],
            input="not valid json{{{",
            capture_output=True,
            text=True,
            timeout=5,
            env=env,
        )
        assert result.returncode == 0
        assert result.stdout.strip() == ""

    def test_empty_stdin_no_crash(self, isolated_home: Path) -> None:
        import os

        env = os.environ.copy()
        env["HOME"] = str(isolated_home)
        env["XDG_CONFIG_HOME"] = str(isolated_home / ".config")

        result = subprocess.run(
            [sys.executable, HOOK_SCRIPT],
            input="",
            capture_output=True,
            text=True,
            timeout=5,
            env=env,
        )
        assert result.returncode == 0
        assert result.stdout.strip() == ""

    def test_missing_tool_input_no_crash(self, isolated_home: Path) -> None:
        payload = {"tool_name": "Bash"}
        _stdout, _stderr, rc = _run_hook(
            payload,
            env_override={
                "HOME": str(isolated_home),
                "XDG_CONFIG_HOME": str(isolated_home / ".config"),
            },
        )
        assert rc == 0

    def test_null_tool_input_no_crash(self, isolated_home: Path) -> None:
        payload = {"tool_name": "Bash", "tool_input": None}
        stdout, _stderr, rc = _run_hook(
            payload,
            env_override={
                "HOME": str(isolated_home),
                "XDG_CONFIG_HOME": str(isolated_home / ".config"),
            },
        )
        assert rc == 0
        assert stdout == ""

    def test_empty_tool_name_no_output(self, isolated_home: Path) -> None:
        payload = {"tool_input": {"command": "git status"}}
        stdout, _stderr, rc = _run_hook(
            payload,
            env_override={
                "HOME": str(isolated_home),
                "XDG_CONFIG_HOME": str(isolated_home / ".config"),
            },
        )
        assert rc == 0
        assert stdout == ""

    def test_logs_enrichment_to_decisions_file(self, isolated_home: Path) -> None:
        config_dir = isolated_home / ".config" / "gir"
        _write_tally(config_dir, PROJECT, [
            {"action_type": "git_safe", "skeleton": "^git\\s+status\\b", "count": 5, "last_command": "git status"},
        ])
        payload = {
            "tool_name": "Bash",
            "tool_input": {"command": "git status"},
            "cwd": str(Path(__file__).parent.parent),
        }
        _run_hook(
            payload,
            env_override={
                "HOME": str(isolated_home),
                "XDG_CONFIG_HOME": str(isolated_home / ".config"),
            },
        )
        log_path = config_dir / "decisions.jsonl"
        assert log_path.exists()
        lines = log_path.read_text().strip().split("\n")
        entry = json.loads(lines[-1])
        assert entry["decision"] == "enriched"
        assert entry["tool"] == "Bash"
