# GIR Roadmap

## v0.1.0 (shipped — PreToolUse era)

The original GIR was a standalone PreToolUse permission firewall with block/ask/abstain
decision tiers. This was superseded by [nah](https://github.com/manuelschipper/nah), which
handles guardrails better. GIR pivoted to a PostToolUse learning companion in v0.2.0.

## v0.2.0 (shipped)

- [x] Pivoted to PostToolUse learning companion for nah
- [x] Tally-based approval tracking per (action_type, skeleton) per project
- [x] Skeleton extraction: generalize commands into reusable patterns via shlex tokenization
- [x] Automatic `nah allow` suggestions at threshold (3+ approvals)
- [x] Auto-run `nah allow` for known action types instead of just suggesting
- [x] Auto-classify and allow unknown MCP tools via nah
- [x] Cleanup tool for removing broken, noisy, and redundant learned patterns
- [x] Relearn tool for retroactive pattern migration
- [x] Promote project-scoped allows to global after 3 projects
- [x] Removed v1 PreToolUse code (hook, config, blocklist)
- [x] 193 tests, 92% coverage

## v0.3.0 (shipped)

- [x] PreToolUse prompt enrichment ([#7](https://github.com/megadoomer-io/gir/issues/7)):
  read-only PreToolUse hook that injects learning context into nah's permission prompts.
  Shows approval count, cross-project presence, and confidence signal (routine/familiar/seen before).
  GIR never blocks or allows; nah still owns the decision. GIR adds signal.

## v0.4.0 (shipped)

Dropped the nah coupling. GIR became a standalone usage recorder + allowlist
promoter for Claude Code's native permission system.

- [x] Honest recording: PostToolUse records every call as usage frequency, with
  no dependency on nah's (now removed) audit log. Previously the recorder only
  tallied when it found a matching "ask" in `nah.log`, which froze when nah was
  unwired — so the counts had drifted from reality.
- [x] Enrichment reworded from "approved Nx" to "used Nx" (honest: GIR never
  observes approvals, only usage), with cross-project counts keyed on the
  skeleton instead of a shared action type, plus a "gir promote" hint on
  read-only MCP tools that aren't in the allowlist yet.
- [x] `gir` CLI ([#3](https://github.com/megadoomer-io/gir/issues/3), partial):
  `gir stats` (most-used skeletons) and `gir promote` (add read-only MCP tools
  to `~/.claude/settings.json`, dry-run by default, `--apply` writes with a
  backup). Interactive `review`/`audit` deferred.
- [x] Promote frequently-used tools into Claude settings
  ([#6](https://github.com/megadoomer-io/gir/issues/6), inverted): the original
  idea was to bootstrap nah's config from Claude settings; with nah gone, the
  useful direction is the reverse — promote GIR's tallies into Claude settings.
- [x] Log rotation: `decisions.jsonl` is capped by size (keeps the most recent
  lines) instead of growing unbounded.

## Future

### Onboarding SKILL.md ([#4](https://github.com/megadoomer-io/gir/issues/4))

A Claude Code skill (`/gir-setup`) that registers the pre/post hooks, verifies
the tally pipeline, and reviews what GIR recorded after the first session.

### Interactive review/audit ([#3](https://github.com/megadoomer-io/gir/issues/3))

`gir review` / `gir audit` — walk through recent usage and candidates
interactively, rather than the one-shot `stats` / `promote` reports.

### Metrics dashboard

`gir dashboard` — usage over time, most-used tools, promotion history.
