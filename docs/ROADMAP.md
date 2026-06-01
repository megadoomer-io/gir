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

## v0.3.0 (next)

### PreToolUse prompt enrichment ([#7](https://github.com/megadoomer-io/gir/issues/7))

Add a read-only PreToolUse companion hook that injects learning context into nah's
permission prompts. When nah pauses on a command, gir annotates the prompt with what
it knows: how many times this pattern has been approved, in how many projects, and a
category label (read-only inspection, git operation, external service call, etc.).

GIR never blocks or allows — nah still owns the decision. GIR adds signal.

### Interactive CLI ([#3](https://github.com/megadoomer-io/gir/issues/3))

```bash
gir review              # Review learned approvals across projects
gir review --project X  # Review for a specific project
gir stats               # Decision log summary
gir suggest             # Propose new config rules from log patterns
gir audit               # Interactive: walk through recent decisions
gir promote             # Move project approval to global
```

### Onboarding SKILL.md ([#4](https://github.com/megadoomer-io/gir/issues/4))

A Claude Code skill (`/gir-setup`) that guides users through installing GIR as a
nah learning companion: registering the PostToolUse hook, verifying the nah log
pipeline, and reviewing what GIR learns after the first session.

### Bootstrap nah config from Claude settings ([#6](https://github.com/megadoomer-io/gir/issues/6))

Import existing Claude Code `settings.json` permission entries and translate them
into nah's config format (`.nah.yaml` action types and tool classifications).
Provides a smoother onboarding than learning from scratch.

## Future

### Log rotation

Decision log grows unbounded. Add rotation (keep last N days or N MB).

### Metrics dashboard

`gir dashboard` — show prompts over time, most-learned patterns, approval frequency.
Visualize how GIR reduces permission prompts over days/weeks.
