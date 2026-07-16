"""Decision logging for GIR."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

# The decision log grows one line per tool call and would otherwise be
# unbounded. When it exceeds MAX_BYTES, keep only the most recent KEEP_LINES.
MAX_LOG_BYTES = 5_000_000
KEEP_LINES = 2000


def rotate_log(path: Path, max_bytes: int = MAX_LOG_BYTES, keep_lines: int = KEEP_LINES) -> None:
    """Trim the log to the last ``keep_lines`` lines if it exceeds ``max_bytes``.

    Best-effort: any error is swallowed so logging never breaks a tool call.
    """
    try:
        if not path.exists() or path.stat().st_size <= max_bytes:
            return
        with open(path) as f:
            lines = f.readlines()
        tail = lines[-keep_lines:]
        with open(path, "w") as f:
            f.writelines(tail)
    except OSError:
        pass


def log_decision(
    *,
    log_file: str,
    tool: str,
    decision: str,
    rule: str,
    command: str | None = None,
    file_path: str | None = None,
    segments: list[str] | None = None,
    context: str | None = None,
    duration_ms: float | None = None,
) -> None:
    """Append a decision record to the JSON lines log file."""
    resolved = Path(log_file).expanduser()
    try:
        resolved.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return

    rotate_log(resolved, MAX_LOG_BYTES, KEEP_LINES)

    entry: dict[str, object] = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "tool": tool,
        "decision": decision,
        "rule": rule,
        "cwd": os.getcwd(),
    }
    if command is not None:
        entry["command"] = command
    if file_path is not None:
        entry["file_path"] = file_path
    if segments is not None and len(segments) > 1:
        entry["segments"] = segments
    if context is not None:
        entry["context"] = context
    if duration_ms is not None:
        entry["duration_ms"] = round(duration_ms, 1)

    try:
        with open(resolved, "a") as f:
            f.write(json.dumps(entry, separators=(",", ":")) + "\n")
    except OSError as e:
        print(f"[gir] log write error: {e}", file=sys.stderr)
