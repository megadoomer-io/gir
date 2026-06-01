#!/usr/bin/env -S uv run
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""GIR v2 PostToolUse observer: learns from nah's ask decisions.

GIR v2 is a learning companion for nah (https://github.com/manuelschipper/nah).
nah handles PreToolUse classification and guardrails. GIR watches PostToolUse
events, correlates with nah's decision log, and tracks approval patterns so it
can suggest nah config changes that reduce future prompts.

Flow:
    1. nah's PreToolUse hook classifies a command as "ask"
    2. User gets prompted by Claude Code, approves the command
    3. Command executes successfully
    4. This PostToolUse hook fires
    5. GIR reads nah's log to find the matching "ask" decision
    6. GIR extracts the action_type and generalizes via skeleton extraction
    7. GIR tallies the (action_type, skeleton) pair per-project
    8. After threshold approvals, GIR runs `nah allow` (project-scoped)
    9. After 3+ projects hit threshold for the same action_type, promotes to global

Register in ~/.claude/settings.json:
{
  "hooks": {
    "PostToolUse": [{
      "matcher": "",
      "hooks": [{"type": "command", "command": "/path/to/gir/gir-post-hook-v2.py", "timeout": 5000}]
    }]
  }
}
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

_REPO_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_REPO_ROOT, "src"))

import gir.log as log_mod  # noqa: E402
import gir.skeleton as skeleton_mod  # noqa: E402
import gir.tally as tally_mod  # noqa: E402

SUGGESTION_THRESHOLD = 3


def _nah_log_path() -> str:
    xdg = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return os.path.join(xdg, "nah", "nah.log")


def _gir_log_path() -> str:
    xdg = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return os.path.join(xdg, "gir", "decisions.jsonl")


def _find_nah_ask(tool_name: str, tool_input: dict[str, object], log_path: str) -> dict[str, object] | None:
    """Find a matching nah 'ask' decision in nah's JSONL log.

    Searches the last 100 lines for a PreToolUse ask decision matching
    this tool call. Returns the full log entry dict if found.

    nah's ``input`` field is the full command text (possibly truncated at ~200
    chars and possibly prefixed with comments). Matching checks whether either
    string contains a significant prefix of the other.
    """
    if not os.path.exists(log_path):
        return None

    command = str(tool_input.get("command", "")) if tool_name == "Bash" else None
    file_path = str(tool_input.get("file_path", "")) if tool_name in ("Edit", "Write") else None

    if not command and not file_path:
        return None

    try:
        with open(log_path) as f:
            lines = f.readlines()
    except OSError:
        return None

    for line in reversed(lines[-100:]):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue

        if entry.get("decision") != "ask":
            continue
        if entry.get("tool") != tool_name:
            continue

        entry_input = str(entry.get("input", ""))

        if command:
            input_lines = entry_input.split("\n")
            bare_input = "\n".join(
                ln for ln in input_lines if not ln.lstrip().startswith("#")
            ).strip()
            cmd_trimmed = command.strip()
            if bare_input.startswith(cmd_trimmed[:60]) or cmd_trimmed.startswith(bare_input[:60]):
                return dict(entry)

        if file_path and (entry_input.strip() == file_path or file_path in entry_input):
            return dict(entry)

    return None


GLOBAL_PROMOTE_THRESHOLD = 3


def _run_nah_allow(action_type: str, project: str, cwd: str) -> str | None:
    """Run `nah allow` to auto-approve a repeated action type.

    Starts with project-scoped allow. If the same action_type has been
    project-allowed in 3+ distinct projects, promotes to global.

    Returns a status message for additionalContext, or None on unrecognized action_type.
    """
    if not action_type or action_type == "unknown":
        return None

    cross_projects = tally_mod.TallyStore.cross_project_count(
        action_type, SUGGESTION_THRESHOLD
    )

    if len(cross_projects) >= GLOBAL_PROMOTE_THRESHOLD:
        return _nah_allow_global(action_type, cross_projects, cwd)

    return _nah_allow_project(action_type, project, cwd)


def _nah_allow_project(action_type: str, project: str, cwd: str) -> str | None:
    """Run `nah allow {action_type} --project`."""
    try:
        result = subprocess.run(
            ["nah", "allow", action_type, "--project"],
            capture_output=True,
            text=True,
            timeout=5,
            cwd=cwd,
        )
        if result.returncode == 0:
            return f"GIR: auto-allowed '{action_type}' for project '{project}' via `nah allow`."
        print(
            f"[gir] nah allow --project failed (rc={result.returncode}): {result.stderr.strip()}",
            file=sys.stderr,
        )
        return (
            f"GIR: tried to auto-allow '{action_type}' but `nah allow` failed. "
            f"Run `nah allow {action_type} --project` manually."
        )
    except FileNotFoundError:
        return (
            f"GIR: `nah` not found on PATH. "
            f"Run `nah allow {action_type} --project` to stop being asked."
        )
    except (subprocess.TimeoutExpired, OSError) as e:
        print(f"[gir] nah allow error: {e}", file=sys.stderr)
        return f"GIR: `nah allow` failed ({e}). Run `nah allow {action_type} --project` manually."


def _nah_allow_global(action_type: str, projects: list[str], cwd: str) -> str | None:
    """Promote to `nah allow {action_type}` (global) after seeing it in 3+ projects."""
    try:
        result = subprocess.run(
            ["nah", "allow", action_type],
            capture_output=True,
            text=True,
            timeout=5,
            cwd=cwd,
        )
        if result.returncode == 0:
            names = ", ".join(projects)
            return (
                f"GIR: promoted '{action_type}' to global allow — "
                f"seen in {len(projects)} projects ({names})."
            )
        print(
            f"[gir] nah allow (global) failed (rc={result.returncode}): {result.stderr.strip()}",
            file=sys.stderr,
        )
        return (
            f"GIR: tried to promote '{action_type}' to global but `nah allow` failed. "
            f"Run `nah allow {action_type}` manually."
        )
    except FileNotFoundError:
        return f"GIR: `nah` not found on PATH. Run `nah allow {action_type}` to allow globally."
    except (subprocess.TimeoutExpired, OSError) as e:
        print(f"[gir] nah allow global error: {e}", file=sys.stderr)
        return f"GIR: `nah allow` failed ({e}). Run `nah allow {action_type}` manually."


def main() -> None:
    start = time.monotonic()

    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, EOFError):
        return

    tool_name = str(payload.get("tool_name", ""))
    tool_input: dict[str, object] = payload.get("tool_input", {})
    cwd = str(payload.get("cwd", os.getcwd()))

    nah_entry = _find_nah_ask(tool_name, tool_input, _nah_log_path())
    if nah_entry is None:
        return

    action_type = str(nah_entry.get("action_type", "unknown"))
    project = tally_mod.project_slug(cwd)

    command = str(tool_input.get("command", "")) if tool_name == "Bash" else None
    file_path = str(tool_input.get("file_path", "")) if tool_name in ("Edit", "Write") else None

    value = command or file_path or ""
    if not value:
        return

    skel = skeleton_mod.extract_skeleton(command) if command else value

    print(
        f"[gir] nah asked about {tool_name} (action_type={action_type}), "
        f"skeleton='{skel}', project='{project}'",
        file=sys.stderr,
    )

    store = tally_mod.TallyStore()
    entry = store.record(
        action_type=action_type,
        skeleton=skel,
        command=value,
        project=project,
    )

    elapsed_ms = (time.monotonic() - start) * 1000
    log_mod.log_decision(
        log_file=_gir_log_path(),
        tool=tool_name,
        decision="learned",
        rule=f"nah-ask:{action_type}:{skel}",
        command=command,
        file_path=file_path,
        duration_ms=elapsed_ms,
    )

    if entry.count >= SUGGESTION_THRESHOLD:
        message = _run_nah_allow(action_type, project, cwd)
        if message:
            output = {
                "hookSpecificOutput": {
                    "hookEventName": "PostToolUse",
                    "additionalContext": message,
                }
            }
            print(json.dumps(output))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"[gir] post-hook-v2 error: {e}", file=sys.stderr)
