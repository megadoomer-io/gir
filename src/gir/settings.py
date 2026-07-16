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

import gir.atomicio as atomicio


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


def _load_settings(path: Path) -> dict[str, object]:
    try:
        with open(path) as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as err:
        raise RuntimeError(f"cannot read settings file {path}: {err}") from err
    if not isinstance(data, dict):
        raise RuntimeError(f"settings file {path} is not a JSON object")
    return data


def _allow_list(data: dict[str, object], path: Path) -> list[str]:
    perms = data.setdefault("permissions", {})
    if not isinstance(perms, dict):
        raise RuntimeError(f"permissions is not an object in {path}")
    allow = perms.setdefault("allow", [])
    if not isinstance(allow, list):
        raise RuntimeError(f"permissions.allow is not a list in {path}")
    return allow


def add_entries(
    entries: list[str],
    path: Path | None = None,
    *,
    backup: bool = True,
) -> AddResult:
    """Add ``entries`` to ``permissions.allow``, skipping already-covered ones.

    New entries are appended (sorted) after the existing ones. The whole file is
    re-serialized with 2-space indentation, so formatting/key order is
    normalized -- but the ``allow`` list's existing order is preserved and only
    additive changes are made.

    Safety: a timestamped backup is written first (unless ``backup=False``);
    the settings file is then re-read under a lock and written atomically, so a
    permission the user (or another writer) added between the initial read and
    the write is not clobbered, and a crash mid-write cannot truncate the live
    file. Entries already present or covered by a ``mcp__<server>__*`` wildcard
    are skipped. Makes no write when nothing new is added.
    """
    resolved = path or default_settings_path()
    result = AddResult()

    data = _load_settings(resolved)
    allow = _allow_list(data, resolved)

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

    with atomicio.file_lock(resolved.with_name(f".{resolved.name}.gir-lock")):
        # Re-read inside the lock so we merge onto the freshest file, preserving
        # any allow entry added externally since our initial read.
        fresh = _load_settings(resolved)
        fresh_allow = _allow_list(fresh, resolved)
        final = [e for e in to_add if not is_allowed(e, fresh_allow) and e not in fresh_allow]
        if not final:
            # A concurrent writer added everything we would have; nothing to do,
            # so don't leave a spurious backup behind.
            return result
        if backup:
            stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime())
            backup_path = resolved.with_name(f"{resolved.name}.gir-bak-{stamp}-{os.getpid()}")
            shutil.copy2(resolved, backup_path)
            result.backup_path = backup_path
        fresh_allow.extend(sorted(final))
        atomicio.atomic_write_text(resolved, json.dumps(fresh, indent=2) + "\n")
        result.added = final

    return result
