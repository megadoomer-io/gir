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
import re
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

    For Bash: matches on command text (prefix comparison, comment-stripped).
    For Edit/Write: matches on file_path.
    For MCP and other tools: matches on tool name alone.
    """
    if not os.path.exists(log_path):
        return None

    command = str(tool_input.get("command", "")) if tool_name == "Bash" else None
    file_path = str(tool_input.get("file_path", "")) if tool_name in ("Edit", "Write") else None
    is_other_tool = not command and not file_path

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

        if is_other_tool:
            return dict(entry)

    return None


GLOBAL_PROMOTE_THRESHOLD = 3

_READ_HINTS = frozenset({
    "get", "list", "read", "search", "fetch", "describe", "view", "show",
    "find", "query", "check", "status", "info", "browse", "explain",
    "inspect", "lookup", "ping", "classify",
})

_WRITE_HINTS = frozenset({
    "create", "write", "update", "delete", "remove", "set", "put", "post",
    "patch", "add", "edit", "save", "apply", "install", "uninstall",
    "allow", "deny", "exec", "run", "start", "stop", "restart", "scale",
    "merge", "close", "transition", "assign", "move", "archive", "use",
    "push", "forward", "send", "schedule", "drain", "cordon", "uncordon",
})


def _infer_mcp_action_type(tool_name: str) -> str | None:
    """Infer a nah action_type for an MCP tool from its method name.

    MCP tool names follow ``mcp__<server>__<method>`` (possibly with extra
    ``__`` segments for plugins). The method part often contains a verb
    (get, list, create, save) that indicates read vs write intent.

    Scans all words in the method name for hint matches, not just the first —
    handles patterns like ``toolManager_getTools`` or ``slack_read_channel``.

    Returns None for non-MCP tools.
    """
    if not tool_name.startswith("mcp__"):
        return None
    parts = tool_name.split("__")
    if len(parts) < 3:
        return "service_write"
    method = parts[-1]
    segments = re.split(r"[_\-]", method)
    words: set[str] = set()
    for seg in segments:
        words.update(w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)", seg))
    read_matches = words & _READ_HINTS
    write_matches = words & _WRITE_HINTS
    if write_matches:
        return "service_write"
    if read_matches:
        return "service_read"
    return "service_write"


def _nah_classify_and_allow(tool_name: str, action_type: str, project: str, cwd: str) -> str | None:
    """Classify an unknown tool and allow its inferred action type."""
    try:
        classify_result = subprocess.run(
            ["nah", "classify", tool_name, action_type],
            capture_output=True,
            text=True,
            timeout=5,
            cwd=cwd,
        )
        if classify_result.returncode != 0:
            print(
                f"[gir] nah classify failed (rc={classify_result.returncode}): "
                f"{classify_result.stderr.strip()}",
                file=sys.stderr,
            )
            return (
                f"GIR: tried to classify '{tool_name}' as '{action_type}' but failed. "
                f"Run `nah classify {tool_name} {action_type}` manually."
            )

        allow_result = subprocess.run(
            ["nah", "allow", action_type],
            capture_output=True,
            text=True,
            timeout=5,
            cwd=cwd,
        )
        if allow_result.returncode == 0:
            return (
                f"GIR: classified '{tool_name}' as '{action_type}' and allowed globally."
            )
        print(
            f"[gir] nah allow failed after classify (rc={allow_result.returncode}): "
            f"{allow_result.stderr.strip()}",
            file=sys.stderr,
        )
        return (
            f"GIR: classified '{tool_name}' as '{action_type}' but allow failed. "
            f"Run `nah allow {action_type}` manually."
        )
    except FileNotFoundError:
        return "GIR: `nah` not found on PATH."
    except (subprocess.TimeoutExpired, OSError) as e:
        print(f"[gir] nah classify+allow error: {e}", file=sys.stderr)
        return None


def _run_nah_allow(action_type: str, tool_name: str, project: str, cwd: str) -> str | None:
    """Run `nah allow` to auto-approve a repeated action type.

    For unknown action types on MCP tools: infers a type, classifies, and allows.
    For known types: project-scoped first, promotes to global after 3+ projects.

    Returns a status message for additionalContext, or None if nothing to do.
    """
    if not action_type:
        return None

    if action_type == "unknown":
        inferred = _infer_mcp_action_type(tool_name)
        if inferred:
            return _nah_classify_and_allow(tool_name, inferred, project, cwd)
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

    value = command or file_path or tool_name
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
        message = _run_nah_allow(action_type, tool_name, project, cwd)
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
