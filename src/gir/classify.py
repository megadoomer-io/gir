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
    # Mutating verbs the original set missed -- each is a real MCP method verb.
    "replace", "rename", "trash", "purge", "upload", "download", "sync",
    "publish", "revoke", "grant", "enable", "disable", "toggle", "reset",
    "clear", "flush", "rotate", "trigger", "dispatch", "execute", "invoke",
    "kill", "terminate", "destroy", "wipe", "truncate", "insert", "duplicate",
    "import", "export", "rerun", "retry", "approve", "reject", "request",
    "subscribe", "unsubscribe", "cancel", "complete", "resolve", "reopen",
    "contribute", "withdraw", "block", "unblock", "mute", "unmute", "comment",
    "react", "star", "pin", "lock", "unlock", "mark",
})

# Nouns that imply the call writes bytes to the local filesystem (downloads,
# media/thumbnail exports), even when the verb reads (e.g. "getImages",
# "getSlideThumbnail"). These classify as writes -- NOT safe to auto-promote --
# UNLESS a query/metadata qualifier below is also present, which marks the noun
# as incidental to a read (e.g. "image_search", "get_image_metadata").
SIDE_EFFECT_TOKENS = frozenset({
    "image", "images", "thumbnail", "thumbnails", "screenshot", "screenshots",
    "photo", "photos", "media", "attachment", "attachments", "blob", "backup",
})

# When one of these appears alongside a side-effect noun, the call is a
# query/metadata read (returns URLs/records), not a bulk local download.
READ_QUALIFIERS = frozenset({
    "search", "list", "query", "find", "count", "metadata", "status", "info",
})


def infer_mcp_action_type(tool_name: str) -> str | None:
    """Infer a read/write action type for an MCP tool from its method name.

    Scans all words in the method name for hint matches, not just the first --
    handles patterns like ``toolManager_getTools`` or ``slack_read_channel``.

    Precedence, all biasing toward "not safe to auto-promote":
      1. a write verb anywhere -> ``service_write`` (if a tool both reads and
         writes, treat it as a write);
      2. a side-effect noun (downloads/media/thumbnail) with no query/metadata
         qualifier -> ``service_write``, because the call writes bytes locally
         ("getImages"); a qualifier ("image_search", "get_image_metadata")
         marks the noun incidental to a read;
      3. a read verb -> ``service_read``;
      4. no recognizable verb -> ``service_write`` (never auto-allow the unknown).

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
    if (words & SIDE_EFFECT_TOKENS) and not (words & READ_QUALIFIERS):
        return "service_write"
    if words & READ_HINTS:
        return "service_read"
    return "service_write"


def is_readonly_mcp(tool_name: str) -> bool:
    """True only for MCP tools whose method name reads like a read-only call."""
    return infer_mcp_action_type(tool_name) == "service_read"
