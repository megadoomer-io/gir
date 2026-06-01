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

A Claude Code skill (`/gir-setup`) that guides users through:
1. Auditing current permission rules
2. Installing and configuring GIR
3. Migrating from built-in rules
4. First-session testing and tuning

## Future

### Session-scoped file ownership ([#1](https://github.com/megadoomer-io/gir/issues/1))

Track what files/directories a session creates via PostToolUse. Allow the same session to modify/delete its own files without prompting.

### Content-aware write blocking ([#2](https://github.com/megadoomer-io/gir/issues/2))

Scan write content for secrets patterns (AWS keys, API tokens, PEM keys) regardless of filename. Opt-in via config.

### MCP tool-specific rules

Add `mcp` section to config for blocking/asking on specific MCP operations (e.g., `mcp__kubectl__kubectl_delete` for production namespaces).

### Log rotation

Decision log grows unbounded. Add rotation (keep last N days or N MB).

### Metrics dashboard

`gir dashboard` -- show prompts over time, most-learned patterns, block frequency. Visualize how GIR improves your workflow over days/weeks.
