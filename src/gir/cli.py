"""GIR command-line interface.

Two subcommands:

    gir stats     -- show the most-used tool/command skeletons across projects
    gir promote   -- add frequently-used read-only MCP tools to the Claude Code
                     allowlist (dry-run by default; --apply writes with a backup)
"""

from __future__ import annotations

import argparse

import gir.promote as promote_mod
import gir.settings as settings_mod
import gir.tally as tally_mod


def _cmd_stats(top: int) -> int:
    stats = tally_mod.aggregate_skeletons()
    if not stats:
        print("No usage recorded yet.")
        return 0
    total_projects = len({p for s in stats for p in s.projects})
    print(f"GIR usage — {len(stats)} skeletons across {total_projects} projects")
    print(f"{'count':>7}  {'projects':>8}  skeleton")
    for stat in stats[:top]:
        print(f"{stat.total_count:>7}  {len(stat.projects):>8}  {stat.skeleton}")
    return 0


def _cmd_promote(min_count: int, min_projects: int, apply: bool) -> int:
    settings_path = settings_mod.default_settings_path()
    allow = settings_mod.load_allow(settings_path)
    cands = promote_mod.candidates(
        allow=allow, min_count=min_count, min_projects=min_projects
    )

    if not cands:
        print(
            "Nothing to promote: no read-only MCP tools above thresholds "
            f"(min-count={min_count}, min-projects={min_projects}) "
            "that aren't already allowed."
        )
        return 0

    print(f"{len(cands)} read-only MCP tool(s) worth allowing:")
    print(f"{'count':>7}  {'projects':>8}  tool")
    for c in cands:
        print(f"{c.total_count:>7}  {len(c.projects):>8}  {c.tool}")
    print("(Bash/Read/Edit/Write are already globally allowed, so they're skipped.)")
    print("Read-only is inferred from the tool name — review each before applying.")

    if not apply:
        print(
            f"\n(dry run) re-run with --apply to add these to {settings_path}. "
            "A timestamped backup is written first."
        )
        return 0

    result = settings_mod.add_entries([c.tool for c in cands], path=settings_path, backup=True)
    if result.added:
        print(f"\nAdded {len(result.added)} entr(y/ies) to {settings_path}")
        if result.backup_path is not None:
            print(f"Backup: {result.backup_path}")
    else:
        print("\nNothing added (all candidates already covered).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gir", description="GIR usage stats and allowlist promotion.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_stats = sub.add_parser("stats", help="show most-used tool/command skeletons")
    p_stats.add_argument("--top", type=int, default=20, help="rows to show (default: 20)")

    p_promote = sub.add_parser("promote", help="add read-only MCP tools to the Claude Code allowlist")
    p_promote.add_argument(
        "--min-count", type=int, default=promote_mod.DEFAULT_MIN_COUNT,
        help=f"minimum total call count (default: {promote_mod.DEFAULT_MIN_COUNT})",
    )
    p_promote.add_argument(
        "--min-projects", type=int, default=promote_mod.DEFAULT_MIN_PROJECTS,
        help=f"minimum distinct projects (default: {promote_mod.DEFAULT_MIN_PROJECTS})",
    )
    p_promote.add_argument("--apply", action="store_true", help="write changes (default: dry run)")

    args = parser.parse_args(argv)

    if args.command == "stats":
        return _cmd_stats(args.top)
    if args.command == "promote":
        return _cmd_promote(args.min_count, args.min_projects, args.apply)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
