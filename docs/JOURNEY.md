# GIR: The Journey So Far

From permission prompt frustration to a learning companion, and the nah experiment that didn't stick.

## The Problem (May 2026)

Mike had 118 hand-curated permission allow rules in Claude Code's `settings.json` and was still getting constant prompts. The pain was threefold:

1. **Command variants break prefix matching.** `kubectl get` is allowed but `kubectl --context=foo get` triggers a new prompt because the flag reorders the match.
2. **Compound commands defeat the system.** Claude Code deliberately always prompts for `cd + git` compounds, regardless of trust level. The docs confirm this is hardcoded.
3. **"Accept edits" mode still prompts.** An observed bug where Edit tool prompts for confirmation even in `acceptEdits` mode.

Adding more rules was whack-a-mole. Every new flag combination, MCP tool, or compound command needed its own entry. The system promised "always allow" and broke the promise. The frustration wasn't about efficiency; it was about contract violation.

## Prior Art: James's Hook Model

James Hounshell (CPE teammate) was already running a hook-based permission model on his personal machine: blanket `Bash` permission in settings + five specialized PreToolUse hooks (`secrets_guard.py`, `git_push_guard.py`, `k8s_readonly.py`, etc.). His subagents run with `bypassPermissions` and the hooks still fire. The hooks ARE the permission system.

Key validation: PreToolUse hooks returning the correct JSON format (`{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow"}}`) bypass ALL built-in permissions, including the hardcoded `cd+git` compound command check. This was verified by direct testing and James's months of production use.

## v0.1.0: The Permission Firewall (May 28, 2026)

Built and shipped in a single session. Designed via `/office-hours`, which produced a 360-line design doc exploring the problem space, James's prior art, and three implementation approaches.

**Initial vision:** A learning firewall. Block dangerous operations (force push to main, `curl | bash`, kubectl delete in prod), let everything else through, and remember what the user approves. On a fresh install, the experience is identical to stock Claude Code. As the user approves commands through normal prompts, GIR's PostToolUse observer records them. Over days/weeks, prompts fade to near-zero organically.

**Key design decision:** The user pushed back on allow-by-default during the session. The final model was "abstain-by-default" (fall through to Claude Code's built-in prompt) with a learning loop. Safer, and matches the new-user experience.

**Shipped:** 10 commits, 163 tests, 86% coverage. Nuked all 118 permission allow rules from settings.json. GIR took over as the permission layer.

**Named after** GIR from Invader Zim, the "security" robot who is hilariously bad at his job. Backronym: Guard, Inspect, Route.

## v0.1.0 Issues (May 29, 2026)

Day 2 revealed problems:

- **Learning bug:** The PostToolUse observer only learned from "ask" decisions (3 out of 536 opportunities). Most user-approved commands hit the "abstain" path. Fixed by matching both "ask" and "abstain" decisions.
- **Subagent gap:** Background subagents can't answer prompts, so GIR's abstain blocks them silently. Initially filed as a quick fix, but the user correctly identified that blindly auto-allowing subagent calls creates a security bypass (spawn subagent to run blocked commands). The blocklist must still apply to subagents.
- **Test contamination:** Tests were writing to production config/log paths instead of isolated temp dirs. Fixed with an autouse `isolated_home` fixture redirecting `HOME` and `XDG_CONFIG_HOME`.
- **Pattern generalization needed:** The learning loop recorded exact escaped commands, which never matched future invocations with different arguments. Needed `shlex.split()` tokenization to extract command skeletons.

## The Pivot: Discovering nah (late May 2026)

Around this time, [nah](https://github.com/manuelschipper/nah) appeared as an open-source PreToolUse permission guard that did the classification/gatekeeping job better than GIR v0.1.0's hand-rolled blocklist. nah offered:

- A built-in taxonomy of ~40 action types (`git_safe`, `git_write`, `filesystem_read`, `network_outbound`, `container_exec`, etc.)
- Command classification tables covering hundreds of common commands
- Configurable policies per action type (allow/ask/block/context)
- Path and host trust systems
- Structured audit logging

GIR's blocklist approach (regex patterns for ~30 dangerous operations) was a subset of what nah's taxonomy provided out of the box. Rather than reinventing nah's classification engine, the decision was to pivot GIR into a learning companion that makes nah smarter over time.

## v0.2.0: The nah Companion (late May 2026)

Complete architecture pivot. GIR stopped being a PreToolUse gatekeeper and became a PostToolUse learning observer for nah.

**New architecture:**
```
Claude wants to run a command
    → nah PreToolUse (classify → policy → allow/ask/block)
    → If "ask": user gets prompted, approves
    → nah PostToolUse (audit log)
    → GIR PostToolUse (read nah.log, tally approvals, suggest config)
```

**New capabilities:**
- Skeleton extraction via `shlex` tokenization with subcommand-depth awareness (e.g., `git commit -m "fix typo"` becomes `^git\s+commit\b`)
- Per-project tally tracking of `(action_type, skeleton)` pairs
- Automatic `nah allow` execution at threshold (3+ approvals of same type)
- Auto-classify unknown MCP tools via `nah classify`
- Cross-project pattern promotion (project rule becomes global after appearing in 3+ projects)
- Cleanup and relearn tools for maintaining the learned pattern store

**Deleted:** All v1 PreToolUse code, blocklist config, and permission decision logic. 193 tests, 92% coverage.

## v0.3.0: PreToolUse Enrichment (June 1-2, 2026)

GIR got a read-only PreToolUse hook that enriches nah's permission prompts with learning context. When nah pauses to ask the user about a command, GIR injects a line showing approval history:

```
GIR: routine — approved 15x in this project, 12 other projects
```

Three confidence tiers: "routine" (5+), "familiar" (3-4), "seen before" (1-2). GIR never blocks or allows; nah owns the decision. GIR adds signal so the user can make informed choices faster.

## The nah Config Audit (June 1, 2026)

After shipping v0.3.0, a comprehensive nah configuration session:

- Triaged all 6 open GIR GitHub issues against the v2 companion identity. Closed #1 (session-scoped file ownership), #2 (content-aware write blocking), and #5 (subagent handling) as "belongs to nah" since they're PreToolUse features incompatible with GIR's PostToolUse role.
- Allowed action types: `filesystem_write`, `lang_exec`, `process_signal`, `service_read`, `service_write`, `git_remote_write`, `obfuscated`
- Trusted 9 paths covering all working directories
- Bulk-classified 150+ MCP tools across all servers (GitHub, Atlassian, Slack, PagerDuty, kubectl, Brave, DDG, claude-mem, Nexus, fetch)
- Classified 8 gstack CLI prefixes as `package_run`
- Created `.nah.yaml` in dotfiles for declarative base config

The tally data from GIR showed 61% of action types were "unknown" in the learning data. nah wasn't classifying most tools meaningfully, so GIR's auto-classify was doing the heavy lifting.

## The Friction (June 1-2, 2026)

Despite extensive configuration, nah continued to block legitimate operations:

### Bug 1: Backslash-newline after `&&`

When a compound command uses `&& \` (backslash line continuation), nah's decomposer leaves a leading newline on the next segment. `\ngit commit` doesn't match `git` as a known command prefix. Falls through to `unknown → ask`.

```bash
# Works:
nah test 'git add file.py && git commit -m "msg"'  # → ALLOW

# Broken:
nah test 'git add file.py && \
git commit -m "msg"'  # → ASK ("unrecognized command")
```

This is one of the most common patterns in Claude Code sessions (the agent frequently chains `git add ... && git commit ...` across multiple lines). Filed as [nah #84](https://github.com/manuelschipper/nah/issues/84).

### Bug 2: If-body command substitution guard

Any `if` block whose body contains `$(...)` (command substitution) is blanket-flagged as `unknown → ask`, even when the substitution is used safely (variable assignment, argument to a classified-safe command).

```bash
# Works:
nah test 'if [ -f /tmp/test ]; then echo "exists"; fi'  # → ALLOW

# Blocked:
nah test 'if [ -f /tmp/test ]; then x=$(cat /tmp/test); echo "$x"; fi'  # → ASK
```

This triggers on every gstack skill preamble, which uses `if` blocks with `$(grep ...)` for variable assignments. Filed as [nah #85](https://github.com/manuelschipper/nah/issues/85).

### Missing classifications

Common tools not in nah's built-in classify table:
- `kubectl` (Bash CLI, not MCP) required manual subcommand-level classification
- `gcloud` fell through to `unknown`
- `kubectx` fell through to `unknown`

### The allowlist treadmill

By this point, the nah configuration had grown to include:
- 7 action type overrides (filesystem_write, lang_exec, process_signal, service_read, service_write, git_remote_write, obfuscated)
- 9 trusted paths
- 150+ MCP tool classifications
- 8 gstack CLI prefix classifications
- 20+ kubectl subcommand classifications
- gcloud, kubectx, kustomize classifications

And commands were still getting blocked by decomposer bugs and overly aggressive control flow guards. The safety net had so many holes that the remaining catches were mostly false positives.

## The Decision: Removing nah (June 2, 2026)

The core tension: nah's threat model assumes commands are dangerous until classified safe. This is reasonable for a general-purpose tool, but it conflicts with the user's workflow where:

1. The user is a principal infrastructure engineer on their own machine
2. All working directories are trusted (personal repos, work repos, dotfiles)
3. The vast majority of commands are routine development operations
4. The user has already validated the safety model through months of experience with Claude Code
5. Subagent workflows (gstack preambles, background tasks) generate complex multi-line shell scripts that nah's static analysis can't handle

nah does catch genuinely dangerous patterns (curl piped to bash, base64-encoded payloads) that Claude Code's native system wouldn't flag. But when 95% of the prompts are false positives on git, kubectl, and gstack preambles, the signal-to-noise ratio isn't worth the friction.

**What stays:** GIR's PostToolUse learning loop and PreToolUse enrichment. These work with Claude Code's native permission system, not just nah. GIR will continue tallying approvals and enriching prompts. The learning data is valuable regardless of which permission system makes the decisions.

**What goes:** All nah hook registrations from `settings.json` (PreToolUse, PostToolUse, PostToolUseFailure). The nah binary and config remain installed for potential future use, but nah is no longer in the decision path.

**What this means for GIR's identity:** GIR returns to being a standalone tool that works with Claude Code's native permission system. The README, roadmap, and issue descriptions that reference nah as a prerequisite need updating. GIR's PostToolUse hook will need to adapt its log-reading logic since it currently parses nah's audit log to extract action types.

## What We Learned

1. **Permission systems need to match the user's trust model.** nah's "classify everything, trust nothing" model works for users who want granular control over every command type. For power users who trust their environment and want minimal friction, the learning-then-allowing model (GIR's original vision) is a better fit.

2. **Static analysis of shell commands has hard limits.** Backslash continuations, command substitutions in control flow, multi-line heredocs, and dynamic evaluation patterns are all legitimate shell constructs that a regex-based classifier struggles with. The more complex the agent's output (gstack preambles, compound git operations), the more false positives.

3. **The companion model worked well.** GIR as a learning observer for nah was a sound architecture. The problem wasn't the companion pattern; it was that the gatekeeper it was companioning had too many false positives.

4. **Bulk classification is unsustainable.** Manually classifying 150+ MCP tools and 20+ kubectl subcommands is not a scalable approach to permission management. The classification should be automatic or community-maintained.

5. **GIR's enrichment has standalone value.** The "routine, approved 15x in this project, 12 other projects" context line is useful regardless of whether nah or Claude Code's native system is making the decision. It helps the user make faster, more informed approval choices.

## The Orphan Bug (discovered June 2026)

The "nah removed, GIR continues to learn" plan from v0.3.0 had a hole nobody
noticed for six weeks: **the PostToolUse recorder was still reading `nah.log`.**

The recorder's first act was `_find_nah_ask()` — search nah's audit log for a
matching "ask" entry, and bail if none was found. Once nah was unwired,
`nah.log` froze. So the recorder kept firing but almost never recorded, and when
it did, it credited the current call to a stale June-2 entry and inherited that
entry's (wrong) action type. The tally counts drifted from reality; the
enrichment line kept saying "approved Nx" for a tool nobody had approved. GIR
had been quietly orphaned from its own data source.

The deeper problem was framing. GIR never actually observed *approvals* —
PreToolUse fires before the user answers, and PostToolUse only fires for calls
that ran (in bypass mode, everything). "approved Nx" was a fiction from the
start; the nah coupling just hid it.

## v0.4.0: Honest Recording + Promote (July 2026)

The fix was to stop pretending and lean into what GIR can honestly know: usage
frequency.

- **Ungated recording.** The PostToolUse hook dropped all nah coupling and now
  records every call as a usage tally, keyed by skeleton (Bash) or tool name
  (MCP/Edit/Write/Read), per project. No external log, no gate.
- **Honest enrichment.** "approved Nx" became "used Nx". The cross-project count
  was keyed on the skeleton (the honest "you've used this exact tool in N
  projects") instead of a shared action type — which had been matching nearly
  every project and reporting absurd counts like "153 other projects" for a
  `Read`.
- **`gir promote`.** The payoff. A `gir` CLI (`stats` + `promote`) that mines the
  tallies for frequently-used, read-only MCP tools not already in
  `~/.claude/settings.json` (wildcard-aware), and adds them — dry-run by default,
  `--apply` writes with a timestamped backup. This automates by command what the
  June 24 session did by hand (52 MCP tools). Bash/Read/Edit/Write are skipped:
  they're already globally allowed, so the only thing that still prompts is MCP.
- **Log rotation.** `decisions.jsonl` (which had grown to ~6MB unbounded) is now
  size-capped.

No data migration was needed: `decisions.jsonl` turned out to be gated the same
way the tallies were (biased subset, not a clean call log), and `promote`
derives read/write from the tool name on the fly, so the existing tally store is
usable as-is. Counts become fully accurate going forward now that recording is
ungated.

## Current State

- **GIR v0.4.0** — standalone usage recorder + allowlist promoter. No nah.
- **PostToolUse** records every call as usage frequency, ungated.
- **PreToolUse** enriches prompts with honest "used Nx" context and flags MCP
  tools worth promoting.
- **`gir promote`** turns recorded usage into Claude Code allowlist entries.
- **Open issues:** #3 (interactive review/audit — stats/promote shipped),
  #4 (onboarding skill).
- **What GIR is now:** a passive usage recorder that does the allowlist
  housekeeping for you, honest about only knowing usage, not approval.
