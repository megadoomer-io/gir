"""Usage tally tracker for GIR.

Tracks how many times each command skeleton (or tool) has run, per project.
The PostToolUse hook records every call; ``gir stats`` and ``gir promote``
aggregate the tallies, and the PreToolUse hook reads them to enrich prompts
with usage context.

Entries are keyed by ``(action_type, skeleton)`` for storage, but every
consumer aggregates by ``skeleton`` (summing across action types), so a
skeleton whose inferred action type changed over time still totals correctly.

Storage layout:
    ~/.config/gir/tallies/
        <project-slug>.json  -- per-project usage tallies
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import gir.atomicio as atomicio


def _config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return Path(xdg) / "gir" / "tallies"


def project_slug(cwd: str | None = None) -> str:
    """Derive a project slug from the git repo root or directory name."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=2,
            cwd=cwd,
        )
        if result.returncode == 0:
            return Path(result.stdout.strip()).name
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    return Path(cwd or os.getcwd()).name


@dataclass
class TallyEntry:
    action_type: str
    skeleton: str
    count: int = 0
    last_command: str = ""


@dataclass
class TallyStore:
    entries: list[TallyEntry] = field(default_factory=list)

    @classmethod
    def load(cls, project: str, config_dir: Path | None = None) -> TallyStore:
        base = config_dir or _config_dir()
        path = base / f"{project}.json"
        if not path.exists():
            return cls()
        try:
            with open(path) as f:
                data = json.load(f)
            entries = [
                TallyEntry(
                    action_type=e["action_type"],
                    skeleton=e["skeleton"],
                    count=e.get("count", 0),
                    last_command=e.get("last_command", ""),
                )
                for e in data.get("entries", [])
            ]
            return cls(entries=entries)
        except (json.JSONDecodeError, KeyError, OSError) as err:
            print(f"[gir] tally load error: {err}", file=sys.stderr)
            return cls()

    def record(
        self,
        *,
        action_type: str,
        skeleton: str,
        command: str = "",
        project: str,
        config_dir: Path | None = None,
    ) -> TallyEntry:
        """Record one tool call and return the updated entry.

        The read-modify-write runs under an exclusive lock and writes
        atomically, so concurrent PostToolUse hooks (parallel tools, subagents)
        can't lose updates or clobber the file for a reader.
        """
        base = config_dir or _config_dir()
        path = base / f"{project}.json"

        with atomicio.file_lock(base / f".{project}.json.lock"):
            store = self.load(project, config_dir=config_dir)

            for entry in store.entries:
                if entry.action_type == action_type and entry.skeleton == skeleton:
                    entry.count += 1
                    entry.last_command = command
                    store._save(path)
                    return entry

            new_entry = TallyEntry(
                action_type=action_type,
                skeleton=skeleton,
                count=1,
                last_command=command,
            )
            store.entries.append(new_entry)
            store._save(path)
            return new_entry

    def get_count(self, action_type: str, skeleton: str) -> int:
        for entry in self.entries:
            if entry.action_type == action_type and entry.skeleton == skeleton:
                return entry.count
        return 0

    @staticmethod
    def cross_project_count(
        action_type: str,
        threshold: int,
        config_dir: Path | None = None,
    ) -> list[str]:
        """Return project slugs where action_type has hit the threshold."""
        base = config_dir or _config_dir()
        projects: list[str] = []
        for path in sorted(base.glob("*.json")):
            try:
                with open(path) as f:
                    data = json.load(f)
                for entry in data.get("entries", []):
                    if entry.get("action_type") == action_type and entry.get("count", 0) >= threshold:
                        projects.append(path.stem)
                        break
            except (json.JSONDecodeError, OSError):
                continue
        return projects

    @staticmethod
    def projects_with_skeleton(
        skeleton: str,
        threshold: int,
        config_dir: Path | None = None,
    ) -> list[str]:
        """Return project slugs where this skeleton's summed count meets threshold.

        Sums across any action-type rows sharing the skeleton within a project.
        This is the honest "you've used this exact tool/command in N projects"
        signal -- unlike ``cross_project_count``, it keys on the skeleton, not
        on a shared action type that would match unrelated tools.
        """
        base = config_dir or _config_dir()
        projects: list[str] = []
        for path in sorted(base.glob("*.json")):
            try:
                with open(path) as f:
                    data = json.load(f)
            except (json.JSONDecodeError, OSError):
                continue
            total = sum(
                e.get("count", 0)
                for e in data.get("entries", [])
                if e.get("skeleton") == skeleton
            )
            if total >= threshold:
                projects.append(path.stem)
        return projects

    def _save(self, path: Path) -> None:
        try:
            data = {
                "entries": [
                    {
                        "action_type": e.action_type,
                        "skeleton": e.skeleton,
                        "count": e.count,
                        "last_command": e.last_command,
                    }
                    for e in self.entries
                ]
            }
            atomicio.atomic_write_text(path, json.dumps(data, indent=2) + "\n")
        except OSError as err:
            print(f"[gir] tally save error: {err}", file=sys.stderr)


@dataclass
class SkeletonStat:
    """Cross-project rollup for one skeleton."""

    skeleton: str
    total_count: int = 0
    projects: list[str] = field(default_factory=list)
    last_command: str = ""


def aggregate_skeletons(config_dir: Path | None = None) -> list[SkeletonStat]:
    """Roll every project's tallies up into one list keyed by skeleton.

    Sums counts across projects and action types, collects the distinct
    projects a skeleton appears in, and keeps the longest ``last_command`` seen
    (a non-empty sample for display). Sorted by total count, descending.
    """
    base = config_dir or _config_dir()
    stats: dict[str, SkeletonStat] = {}
    for path in sorted(base.glob("*.json")):
        project = path.stem
        try:
            with open(path) as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue
        for entry in data.get("entries", []):
            skel = entry.get("skeleton")
            if not skel:
                continue
            count = entry.get("count", 0)
            stat = stats.get(skel)
            if stat is None:
                stat = SkeletonStat(skeleton=skel)
                stats[skel] = stat
            stat.total_count += count
            if project not in stat.projects:
                stat.projects.append(project)
            cmd = entry.get("last_command", "")
            if len(cmd) > len(stat.last_command):
                stat.last_command = cmd
    return sorted(stats.values(), key=lambda s: s.total_count, reverse=True)
