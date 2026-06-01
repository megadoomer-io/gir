#!/usr/bin/env python3
"""GIR cleanup: remove broken, noisy, and redundant learned patterns.

Scans all learned approval files and removes:
  - Broken multi-line patterns (malformed fragments)
  - Noise patterns (shell syntax tokens, not real commands)
  - Subsumed exact-match patterns (covered by existing skeletons)

Usage:
    python3 gir-cleanup.py [--dry-run] [--verbose]
"""

from __future__ import annotations

import argparse
import os
import sys

_REPO_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_REPO_ROOT, "src"))

import gir.cleanup as cleanup_mod  # noqa: E402
import gir.log as log_mod  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean up GIR learned approval stores")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be removed without writing")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show each removal with category")
    args = parser.parse_args()

    if args.dry_run:
        print("[gir cleanup] DRY RUN -- no changes will be written")
        print()

    if args.dry_run:
        import tempfile
        from pathlib import Path

        import gir.learned as learned_mod

        real_dir = learned_mod._config_dir()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for f in real_dir.glob("*.json"):
                (tmp_dir / f.name).write_text(f.read_text())
            stats = cleanup_mod.cleanup(config_dir=tmp_dir)
    else:
        stats = cleanup_mod.cleanup()

    if args.verbose or args.dry_run:
        for detail in stats.details:
            print(f"[gir cleanup] {detail}")
        print()

    removed = stats.removed_broken + stats.removed_noise + stats.removed_subsumed
    print(f"[gir cleanup] Processed {stats.files_processed} files, {stats.total_before} patterns")
    print(f"[gir cleanup]   {stats.removed_broken} broken (multi-line fragments)")
    print(f"[gir cleanup]   {stats.removed_noise} noise (non-command skeletons)")
    print(f"[gir cleanup]   {stats.removed_subsumed} subsumed (covered by skeletons)")
    print("[gir cleanup]   ----")
    print(f"[gir cleanup]   {removed} removed, {stats.total_after} remaining")

    if not args.dry_run and removed > 0:
        xdg = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
        log_file = os.path.join(xdg, "gir", "decisions.jsonl")
        log_mod.log_decision(
            log_file=log_file,
            tool="gir-cleanup",
            decision="cleaned",
            rule=f"removed:{removed}",
        )
        print(f"\n[gir cleanup] Logged to {log_file}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"[gir cleanup] error: {e}", file=sys.stderr)
        sys.exit(1)
