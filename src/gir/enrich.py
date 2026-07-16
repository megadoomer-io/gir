"""PreToolUse prompt enrichment for GIR.

Looks up how often a tool/command skeleton has run and formats a familiarity
signal for the user. The PreToolUse hook injects this line so that, when Claude
Code pauses to ask about a tool, the user can see how routine it is.

GIR never blocks or allows -- Claude Code owns the decision. GIR adds signal.
The count is honest usage frequency ("used Nx"), not an approval count: GIR
records every call the PostToolUse hook sees, whether or not it was prompted.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import gir.classify as classify_mod
import gir.settings as settings_mod
import gir.tally as tally_mod

if TYPE_CHECKING:
    from pathlib import Path

THRESHOLD_ROUTINE = 5
THRESHOLD_FAMILIAR = 3
THRESHOLD_SEEN = 1


def enrich(
    project: str,
    skeleton: str,
    config_dir: Path | None = None,
    settings_path: Path | None = None,
) -> str | None:
    """Look up usage history and return an enrichment message.

    Args:
        project: Project slug (from git repo root or directory name).
        skeleton: Command skeleton regex or tool/path identifier.
        config_dir: Override tally storage directory (for testing).
        settings_path: Override Claude Code settings path (for testing).

    Returns:
        A one-line enrichment string, or None if no relevant data exists.
    """
    store = tally_mod.TallyStore.load(project, config_dir=config_dir)
    if not store.entries:
        return None

    matches = [e for e in store.entries if e.skeleton == skeleton]
    if not matches:
        return None

    total_count = sum(e.count for e in matches)
    if total_count < THRESHOLD_SEEN:
        return None

    # Honest cross-project signal: projects where this exact skeleton has run,
    # not projects that happen to share an action type. Exclude the current one.
    projects = tally_mod.TallyStore.projects_with_skeleton(
        skeleton, THRESHOLD_SEEN, config_dir=config_dir
    )
    other_project_count = max(0, len(projects) - 1)

    promote_hint = _is_promotable(skeleton, settings_path)

    return _format_message(total_count, other_project_count, promote_hint=promote_hint)


def _is_promotable(skeleton: str, settings_path: Path | None) -> bool:
    """True if this is a read-only MCP tool not yet covered by the allowlist."""
    if not classify_mod.is_readonly_mcp(skeleton):
        return False
    allow = settings_mod.load_allow(settings_path)
    return not settings_mod.is_allowed(skeleton, allow)


def _format_message(count: int, other_projects: int, *, promote_hint: bool = False) -> str:
    if count >= THRESHOLD_ROUTINE:
        signal = "routine"
    elif count >= THRESHOLD_FAMILIAR:
        signal = "familiar"
    else:
        signal = "seen before"

    msg = f"GIR: {signal} — used {count}x in this project"
    if other_projects > 0:
        label = "other project" if other_projects == 1 else "other projects"
        msg += f", {other_projects} {label}"
    if promote_hint:
        msg += " · not in allow (gir promote)"
    return msg
