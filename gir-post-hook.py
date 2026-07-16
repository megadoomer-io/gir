#!/usr/bin/env -S uv run
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""GIR PostToolUse recorder: tallies every tool call as usage frequency.

GIR watches PostToolUse events and records how often each tool/command
skeleton runs, per project. It is a passive recorder -- it never blocks,
allows, or prompts. The tallies feed two things:

    - PreToolUse enrichment (gir-pre-hook.py) shows "used Nx" context.
    - `gir promote` proposes frequently-used read-only MCP tools for the
      Claude Code allowlist.

Every call is recorded, regardless of permission mode. In bypass mode nothing
prompts, but the recorder still runs, so the frequency data stays complete.

Register in ~/.claude/settings.json:
{
  "hooks": {
    "PostToolUse": [{
      "matcher": "",
      "hooks": [{"type": "command", "command": "/path/to/gir/gir-post-hook.py", "timeout": 5000}]
    }]
  }
}
"""

from __future__ import annotations

import json
import os
import sys
import time

_REPO_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_REPO_ROOT, "src"))

import gir.classify as classify_mod  # noqa: E402
import gir.log as log_mod  # noqa: E402
import gir.skeleton as skeleton_mod  # noqa: E402
import gir.tally as tally_mod  # noqa: E402


def _gir_log_path() -> str:
    xdg = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return os.path.join(xdg, "gir", "decisions.jsonl")


def _derive_skeleton(tool_name: str, tool_input: dict[str, object]) -> str:
    """Derive the tally key for a tool call.

    Bash generalizes to a command skeleton. Edit/Write/Read and MCP tools key
    on the tool name -- per-file paths would explode the store and aren't
    promotable, and the tool name is exactly what promotion needs for MCP.
    """
    if tool_name == "Bash":
        command = str(tool_input.get("command", ""))
        return skeleton_mod.extract_skeleton(command) if command else tool_name
    return tool_name


def main() -> None:
    start = time.monotonic()

    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, EOFError):
        return

    tool_name = str(payload.get("tool_name", ""))
    if not tool_name:
        return
    tool_input: dict[str, object] = payload.get("tool_input", {})
    if not isinstance(tool_input, dict):
        tool_input = {}
    cwd = str(payload.get("cwd", os.getcwd()))

    project = tally_mod.project_slug(cwd)
    skel = _derive_skeleton(tool_name, tool_input)
    # action_type is a derived attribute (read/write) used only to filter MCP
    # tools during promotion. Non-MCP tools get "". Consumers aggregate by
    # skeleton, so a skeleton's rows still sum correctly across action types.
    action_type = classify_mod.infer_mcp_action_type(tool_name) or ""

    command = str(tool_input.get("command", "")) if tool_name == "Bash" else ""
    value = command or tool_name

    store = tally_mod.TallyStore()
    store.record(action_type=action_type, skeleton=skel, command=value, project=project)

    elapsed_ms = (time.monotonic() - start) * 1000
    log_mod.log_decision(
        log_file=_gir_log_path(),
        tool=tool_name,
        decision="recorded",
        rule=f"post:{skel}",
        command=command or None,
        duration_ms=elapsed_ms,
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"[gir] post-hook error: {e}", file=sys.stderr)
