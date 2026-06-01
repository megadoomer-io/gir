#!/usr/bin/env -S uv run
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""GIR PreToolUse enrichment: adds learning context to permission prompts.

GIR is a learning companion for nah (https://github.com/manuelschipper/nah).
This PreToolUse hook injects context about previously approved patterns into
nah's permission prompts, so the user knows whether a command is routine or new.

GIR never blocks or allows -- nah owns the decision. GIR adds signal.

Register in ~/.claude/settings.json alongside nah's PreToolUse hooks:
{
  "hooks": {
    "PreToolUse": [{
      "matcher": "",
      "hooks": [{"type": "command", "command": "/path/to/gir/gir-pre-hook.py", "timeout": 2000}]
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

import gir.enrich as enrich_mod  # noqa: E402
import gir.log as log_mod  # noqa: E402
import gir.skeleton as skeleton_mod  # noqa: E402
import gir.tally as tally_mod  # noqa: E402


def _gir_log_path() -> str:
    xdg = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return os.path.join(xdg, "gir", "decisions.jsonl")


def _derive_skeleton(tool_name: str, tool_input: dict[str, object]) -> str:
    """Derive a tally-lookup skeleton from PreToolUse input."""
    if tool_name == "Bash":
        command = str(tool_input.get("command", ""))
        return skeleton_mod.extract_skeleton(command) if command else tool_name
    if tool_name in ("Edit", "Write"):
        file_path = str(tool_input.get("file_path", ""))
        return file_path if file_path else tool_name
    return tool_name


def main() -> None:
    start = time.monotonic()

    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, EOFError):
        return

    tool_name = str(payload.get("tool_name", ""))
    tool_input: dict[str, object] = payload.get("tool_input", {})
    cwd = str(payload.get("cwd", os.getcwd()))

    project = tally_mod.project_slug(cwd)
    skeleton = _derive_skeleton(tool_name, tool_input)

    result = enrich_mod.enrich(project, skeleton)

    elapsed_ms = (time.monotonic() - start) * 1000

    if result is not None:
        log_mod.log_decision(
            log_file=_gir_log_path(),
            tool=tool_name,
            decision="enriched",
            rule=f"pre:{skeleton}",
            command=str(tool_input.get("command", "")) if tool_name == "Bash" else None,
            file_path=str(tool_input.get("file_path", "")) if tool_name in ("Edit", "Write") else None,
            context=result,
            duration_ms=elapsed_ms,
        )
        output = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "additionalContext": result,
            }
        }
        print(json.dumps(output))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"[gir] pre-hook error: {e}", file=sys.stderr)
