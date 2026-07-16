"""Decision logging for GIR."""

from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from pathlib import Path

import gir.atomicio as atomicio

# The decision log grows one line per tool call and would otherwise be
# unbounded. When it exceeds MAX_LOG_BYTES, keep the most recent lines that fit
# the budget (at most KEEP_LINES). Individual fields are capped so a single
# giant command line can't defeat rotation.
MAX_LOG_BYTES = 5_000_000
KEEP_LINES = 2000
MAX_FIELD_CHARS = 500


def _truncate(value: str) -> str:
    if len(value) <= MAX_FIELD_CHARS:
        return value
    return value[:MAX_FIELD_CHARS] + "... (truncated)"


def rotate_log(path: Path, max_bytes: int = MAX_LOG_BYTES, keep_lines: int = KEEP_LINES) -> None:
    """Trim the log to a bounded tail when it exceeds ``max_bytes``.

    Keeps the last ``keep_lines`` lines, then drops oldest-kept lines until the
    retained text is under ``max_bytes`` -- so rotation converges even if those
    lines are individually large (it doesn't rewrite the whole file every call).
    Always keeps at least the newest line, even if it alone exceeds ``max_bytes``
    (never discard the most recent record); with field truncation upstream a
    single line stays far under any real budget. Written atomically. Best-effort:
    any error is swallowed so logging never breaks a tool call.

    Callers that also append should hold a lock across rotate + append (see
    ``log_decision``) so a concurrent append isn't dropped by the rewrite.
    """
    try:
        if not path.exists() or path.stat().st_size <= max_bytes:
            return
        with open(path) as f:
            lines = f.readlines()
    except OSError:
        return

    tail = lines[-keep_lines:]
    size = sum(len(ln.encode("utf-8", "replace")) for ln in tail)
    while len(tail) > 1 and size > max_bytes:
        size -= len(tail[0].encode("utf-8", "replace"))
        tail = tail[1:]

    with contextlib.suppress(OSError):
        atomicio.atomic_write_text(path, "".join(tail))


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

    entry: dict[str, object] = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "tool": tool,
        "decision": decision,
        "rule": rule,
        "cwd": os.getcwd(),
    }
    if command is not None:
        entry["command"] = _truncate(command)
    if file_path is not None:
        entry["file_path"] = file_path
    if segments is not None and len(segments) > 1:
        entry["segments"] = segments
    if context is not None:
        entry["context"] = _truncate(context)
    if duration_ms is not None:
        entry["duration_ms"] = round(duration_ms, 1)

    line = json.dumps(entry, separators=(",", ":")) + "\n"

    # Hold the lock across rotate + append so a concurrent hook's line isn't
    # dropped by the rotation rewrite.
    with atomicio.file_lock(resolved.with_name(f".{resolved.name}.lock")):
        rotate_log(resolved, MAX_LOG_BYTES, KEEP_LINES)
        try:
            with open(resolved, "a") as f:
                f.write(line)
        except OSError as e:
            print(f"[gir] log write error: {e}", file=sys.stderr)
