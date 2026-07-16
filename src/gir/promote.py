"""Propose Claude Code allowlist additions from GIR's usage tallies.

A candidate is a read-only MCP tool that GIR has seen used enough, across
enough projects, and that Claude Code's ``permissions.allow`` does not already
cover (directly or via a ``mcp__<server>__*`` wildcard).

Bash, Read, Edit, and Write are deliberately excluded: they are already
globally allowed in the target settings, so promoting them is noise. Only MCP
tools -- the things that actually still prompt -- are considered, and only the
read-only ones, so promotion never auto-allows a tool that writes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import gir.classify as classify_mod
import gir.settings as settings_mod
import gir.tally as tally_mod

if TYPE_CHECKING:
    from pathlib import Path

DEFAULT_MIN_COUNT = 3
DEFAULT_MIN_PROJECTS = 1


@dataclass
class Candidate:
    tool: str
    total_count: int
    projects: list[str]


def candidates(
    *,
    allow: list[str],
    config_dir: Path | None = None,
    min_count: int = DEFAULT_MIN_COUNT,
    min_projects: int = DEFAULT_MIN_PROJECTS,
) -> list[Candidate]:
    """Return read-only MCP tools worth adding to ``allow``, most-used first.

    Args:
        allow: The current ``permissions.allow`` list (for coverage checks).
        config_dir: Override the tally directory (for testing).
        min_count: Minimum total call count across all projects.
        min_projects: Minimum number of distinct projects the tool appears in.
    """
    out: list[Candidate] = []
    for stat in tally_mod.aggregate_skeletons(config_dir=config_dir):
        tool = stat.skeleton
        if not classify_mod.is_readonly_mcp(tool):
            continue
        if settings_mod.is_allowed(tool, allow):
            continue
        if stat.total_count < min_count:
            continue
        if len(stat.projects) < min_projects:
            continue
        out.append(
            Candidate(
                tool=tool,
                total_count=stat.total_count,
                projects=sorted(stat.projects),
            )
        )
    return out
