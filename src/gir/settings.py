"""Read and write the Claude Code permission allowlist.

GIR promotes frequently-used, read-only MCP tools into Claude Code's native
``permissions.allow`` list in ``~/.claude/settings.json``. This module is the
only place that reads or writes that file.

Allow entries for MCP tools take two shapes:

    mcp__<server>__<method>   -- a single tool
    mcp__<server>__*          -- every tool on that server (wildcard)

``is_allowed`` treats a tool as covered when either an exact entry OR a
matching server wildcard is present, so promotion never re-adds a tool that a
wildcard already covers.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path


def default_settings_path() -> Path:
    """Resolve ``~/.claude/settings.json`` (honors a redirected HOME)."""
    return Path(os.path.expanduser("~/.claude/settings.json"))


def load_allow(path: Path | None = None) -> list[str]:
    """Return the ``permissions.allow`` list, or ``[]`` on any error."""
    resolved = path or default_settings_path()
    try:
        with open(resolved) as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return []
    perms = data.get("permissions")
    if not isinstance(perms, dict):
        return []
    allow = perms.get("allow")
    if not isinstance(allow, list):
        return []
    return [str(x) for x in allow]


def _server_of(tool_name: str) -> str | None:
    """Return ``mcp__<server>`` for an MCP tool, else None."""
    if not tool_name.startswith("mcp__"):
        return None
    parts = tool_name.split("__")
    if len(parts) < 3:
        return None
    return "__".join(parts[:2])


def is_allowed(tool_name: str, allow: list[str]) -> bool:
    """True if ``tool_name`` is covered by the allow list.

    Matches an exact entry, or -- for MCP tools -- a ``mcp__<server>__*``
    wildcard that covers the whole server.
    """
    if tool_name in allow:
        return True
    server = _server_of(tool_name)
    return server is not None and f"{server}__*" in allow


@dataclass
class AddResult:
    added: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    backup_path: Path | None = None


def add_entries(
    entries: list[str],
    path: Path | None = None,
    *,
    backup: bool = True,
) -> AddResult:
    """Append ``entries`` to ``permissions.allow``, skipping already-covered ones.

    Preserves the existing list order and appends new entries (sorted) at the
    end, so the diff is minimal. Writes a timestamped backup alongside the
    settings file before modifying it (unless ``backup=False``). Existing
    entries and entries already covered by a server wildcard are skipped.

    Returns an :class:`AddResult` describing what changed. Makes no write when
    nothing new is added.
    """
    resolved = path or default_settings_path()
    result = AddResult()

    try:
        with open(resolved) as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as err:
        raise RuntimeError(f"cannot read settings file {resolved}: {err}") from err

    perms = data.setdefault("permissions", {})
    if not isinstance(perms, dict):
        raise RuntimeError(f"permissions is not an object in {resolved}")
    allow = perms.setdefault("allow", [])
    if not isinstance(allow, list):
        raise RuntimeError(f"permissions.allow is not a list in {resolved}")

    to_add: list[str] = []
    seen = set(allow)
    for entry in entries:
        if is_allowed(entry, allow) or entry in seen:
            result.skipped.append(entry)
            continue
        to_add.append(entry)
        seen.add(entry)

    if not to_add:
        return result

    if backup:
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime())
        backup_path = resolved.with_name(f"{resolved.name}.gir-bak-{stamp}")
        shutil.copy2(resolved, backup_path)
        result.backup_path = backup_path

    allow.extend(sorted(to_add))
    result.added = to_add

    with open(resolved, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")

    return result
