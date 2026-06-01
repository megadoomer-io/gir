"""PreToolUse prompt enrichment for GIR.

Looks up approval history for a command skeleton and formats a
confidence signal for the user. Called by the PreToolUse hook to
inject learning context into nah's permission prompts.

GIR never blocks or allows — nah owns the decision. GIR adds signal.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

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
) -> str | None:
    """Look up approval history and return an enrichment message.

    Args:
        project: Project slug (from git repo root or directory name).
        skeleton: Command skeleton regex or tool/path identifier.
        config_dir: Override tally storage directory (for testing).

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

    best_match = max(matches, key=lambda e: e.count)
    cross_projects = tally_mod.TallyStore.cross_project_count(
        best_match.action_type,
        THRESHOLD_SEEN,
        config_dir=config_dir,
    )
    other_project_count = max(0, len(cross_projects) - 1)

    return _format_message(total_count, other_project_count)


def _format_message(count: int, other_projects: int) -> str:
    if count >= THRESHOLD_ROUTINE:
        signal = "routine"
    elif count >= THRESHOLD_FAMILIAR:
        signal = "familiar"
    else:
        signal = "seen before"

    msg = f"GIR: {signal} — approved {count}x in this project"
    if other_projects > 0:
        label = "other project" if other_projects == 1 else "other projects"
        msg += f", {other_projects} {label}"
    return msg
