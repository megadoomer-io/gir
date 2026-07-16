"""Read/write intent classification for tool calls.

GIR records the frequency of every tool call and, for MCP tools, needs to
know whether a call is read-only (safe to promote into a permission allowlist)
or a write. MCP tool names follow ``mcp__<server>__<method>`` (possibly with
extra ``__`` segments for plugins). The method part usually contains a verb
(get, list, create, save) that indicates read vs write intent.

This module is the single source of that heuristic, shared by the PostToolUse
recorder and the ``gir promote`` command.
"""

from __future__ import annotations

import re

READ_HINTS = frozenset({
    "get", "list", "read", "search", "fetch", "describe", "view", "show",
    "find", "query", "check", "status", "info", "browse", "explain",
    "inspect", "lookup", "ping", "classify",
})

WRITE_HINTS = frozenset({
    "create", "write", "update", "delete", "remove", "set", "put", "post",
    "patch", "add", "edit", "save", "apply", "install", "uninstall",
    "allow", "deny", "exec", "run", "start", "stop", "restart", "scale",
    "merge", "close", "transition", "assign", "move", "archive", "use",
    "push", "forward", "send", "schedule", "drain", "cordon", "uncordon",
})


def infer_mcp_action_type(tool_name: str) -> str | None:
    """Infer a read/write action type for an MCP tool from its method name.

    Scans all words in the method name for hint matches, not just the first --
    handles patterns like ``toolManager_getTools`` or ``slack_read_channel``.

    A write hint anywhere wins over a read hint (safer default: if a tool both
    reads and writes, treat it as a write). Tools with no recognizable verb
    default to ``service_write`` so promotion never auto-allows an unclassified
    tool as read-only.

    Returns ``None`` for non-MCP tools.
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
    if words & WRITE_HINTS:
        return "service_write"
    if words & READ_HINTS:
        return "service_read"
    return "service_write"


def is_readonly_mcp(tool_name: str) -> bool:
    """True only for MCP tools whose method name reads like a read-only call."""
    return infer_mcp_action_type(tool_name) == "service_read"
