"""Cleanup learned approval stores by removing broken, noisy, and redundant patterns.

Three categories of removable patterns:

1. **Broken** — Bash patterns containing literal newlines (``\\n``). These are
   malformed multi-line fragments from compound commands that were escaped as a
   block instead of being decomposed first.

2. **Noise** — Bash skeleton patterns whose "command" isn't a real binary
   (e.g., ``^then\\b``, ``^\\#\\b``). These are shell syntax tokens that leaked
   through decomposition.

3. **Subsumed** — Exact-match Bash patterns that are already covered by an
   existing skeleton in the same scope file. The skeleton generalizes them,
   so the exact match adds no value.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

import gir.learned as learned_mod
import gir.relearn as relearn_mod
import gir.skeleton as skeleton_mod

KNOWN_COMMANDS: frozenset[str] = frozenset(
    list(skeleton_mod.SUBCOMMAND_DEPTH.keys())
    + list(skeleton_mod.PASS_THROUGH.keys())
    + [
        "grep",
        "find",
        "ls",
        "cat",
        "rm",
        "cp",
        "mv",
        "mkdir",
        "chmod",
        "chown",
        "wc",
        "head",
        "tail",
        "sort",
        "diff",
        "cd",
        "echo",
        "true",
        "false",
        "test",
        "pwd",
        "date",
        "env",
        "which",
        "whoami",
        "touch",
        "sed",
        "awk",
        "cut",
        "tr",
        "xargs",
        "tee",
        "tar",
        "unzip",
        "zip",
        "curl",
        "wget",
        "jq",
        "yq",
        "python3",
        "python",
        "node",
        "ruby",
        "perl",
        "bash",
        "sh",
        "zsh",
        "colima",
        "pre-commit",
        "shellcheck",
        "ruff",
        "mypy",
        "pytest",
        "black",
        "isort",
        "yamllint",
        "yamlfmt",
        "kubeconform",
        "kubeseal",
        "kustomize",
        "argocd",
        "kubectx",
        "kubens",
        "stern",
        "k9s",
        "bat",
        "fd",
        "rg",
        "fzf",
        "tmux",
        "screen",
        "htop",
        "top",
        "ps",
        "kill",
        "killall",
        "lsof",
        "stow",
        "ln",
        "readlink",
        "realpath",
        "basename",
        "dirname",
        "stat",
        "file",
        "less",
        "more",
        "nano",
        "vim",
        "vi",
        "open",
        "pbcopy",
        "pbpaste",
        "say",
        "osascript",
        "defaults",
        "launchctl",
        "caffeinate",
        "sips",
        "mdls",
        "mdfind",
        "plutil",
        "xcodebuild",
        "xcrun",
        "swift",
        "swiftc",
        "pip-audit",
        "bandit",
        "safety",
        "trivy",
        "grype",
        "syft",
        "cosign",
        "crane",
        "skopeo",
    ]
)

_SKELETON_RE = re.compile(r"^\^(.+?)(?:\\s\+.+)?\\b$")


@dataclass
class CleanupStats:
    files_processed: int = 0
    total_before: int = 0
    total_after: int = 0
    removed_broken: int = 0
    removed_noise: int = 0
    removed_subsumed: int = 0
    details: list[str] = field(default_factory=list)


def _is_broken(pattern: str) -> bool:
    """Check if a pattern contains literal newlines (malformed multi-line fragment)."""
    return "\n" in pattern


def _extract_skeleton_command(pattern: str) -> str | None:
    """Extract the base command name from a skeleton pattern.

    Returns the command name (e.g., "git" from ``^git\\s+commit\\b``)
    or None if the pattern isn't a skeleton.
    """
    m = _SKELETON_RE.match(pattern)
    if m:
        raw = m.group(1)
        return re.sub(r"\\(.)", r"\1", raw)
    return None


def _is_noise(pattern: str) -> bool:
    """Check if a skeleton pattern's command isn't a known real binary."""
    if not relearn_mod._is_skeleton(pattern):
        return False
    cmd = _extract_skeleton_command(pattern)
    if cmd is None:
        return False
    return cmd not in KNOWN_COMMANDS


def _is_subsumed(pattern: str, skeletons: list[str]) -> bool:
    """Check if an exact-match pattern is covered by an existing skeleton."""
    if relearn_mod._is_skeleton(pattern):
        return False

    command = relearn_mod._unescape_re(pattern)
    for skel in skeletons:
        try:
            if re.search(skel, command, re.IGNORECASE):
                return True
        except re.error:
            continue
    return False


def cleanup(config_dir: Path | None = None) -> CleanupStats:
    """Remove broken, noisy, and redundant patterns from learned stores."""
    base = config_dir or learned_mod._config_dir()
    stats = CleanupStats()

    for path in sorted(base.glob("*.json")):
        stats.files_processed += 1
        store = learned_mod.LearnedStore._load_file(path)
        stats.total_before += len(store.approvals)

        bash_skeletons = [
            a.pattern
            for a in store.approvals
            if a.tool in ("Bash", "*") and relearn_mod._is_skeleton(a.pattern)
        ]

        keep: list[learned_mod.LearnedApproval] = []

        for approval in store.approvals:
            if approval.tool not in ("Bash", "*"):
                keep.append(approval)
                continue

            if _is_broken(approval.pattern):
                stats.removed_broken += 1
                short = repr(approval.pattern[:50])
                stats.details.append(f"  broken: [{path.stem}] {short}")
                continue

            if _is_noise(approval.pattern):
                stats.removed_noise += 1
                stats.details.append(f"  noise:  [{path.stem}] {approval.pattern}")
                continue

            if not relearn_mod._is_skeleton(approval.pattern) and _is_subsumed(
                approval.pattern, bash_skeletons
            ):
                stats.removed_subsumed += 1
                short = approval.pattern[:60]
                if len(approval.pattern) > 60:
                    short += "..."
                stats.details.append(f"  subsumed: [{path.stem}] {short}")
                continue

            keep.append(approval)

        stats.total_after += len(keep)

        store.approvals = keep
        store._save(path)

    return stats
