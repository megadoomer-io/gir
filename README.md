# GIR

**Guard, Inspect, Route** — records how often you use each tool in Claude Code, enriches permission prompts with that usage context, and promotes your frequently-used read-only MCP tools into the native allowlist so you stop being asked.

## The problem

Claude Code's `permissions.allow` list is manual. Every new MCP tool, flag combination, or command variant means another prompt and another hand-added entry. You end up either babysitting a growing allowlist or running in bypass mode and losing the guardrail entirely.

GIR watches what you actually use, then turns that into allowlist entries you can review and apply in one command — targeting the thing that actually still prompts: MCP tools.

## How it works

GIR is a passive recorder. It never blocks, allows, or prompts — Claude Code owns every permission decision. GIR adds signal and automates the housekeeping.

```
Claude runs a tool
   │
   ├─ PreToolUse  (gir-pre-hook.py)
   │     look up usage tally → inject "GIR: routine — used 15x in this project"
   │     flag read-only MCP tools not yet in the allowlist ("gir promote")
   │
   └─ PostToolUse (gir-post-hook.py)
         generalize the call → skeleton (Bash) or tool name (MCP/Edit/…)
         record one usage tally per (skeleton, project)   ← every call, ungated

Later, on demand:
   gir stats      show most-used skeletons across projects
   gir promote    add frequent read-only MCP tools to ~/.claude/settings.json
```

Recording is ungated: it runs on every call regardless of permission mode, so the frequency data stays complete even in bypass mode.

## Install

```bash
git clone git@github.com:megadoomer-io/gir.git ~/src/github.com/megadoomer-io/gir
cd ~/src/github.com/megadoomer-io/gir
uv sync --all-groups
```

Register both hooks in `~/.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "",
        "hooks": [
          {"type": "command", "command": "~/src/github.com/megadoomer-io/gir/gir-pre-hook.py", "timeout": 2000}
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "",
        "hooks": [
          {"type": "command", "command": "~/src/github.com/megadoomer-io/gir/gir-post-hook.py", "timeout": 5000}
        ]
      }
    ]
  }
}
```

The PreToolUse hook is optional (it only adds the prompt-enrichment line); the PostToolUse hook is what records usage.

## CLI

GIR installs a `gir` console script.

```bash
gir stats               # most-used tool/command skeletons across all projects
gir stats --top 40

gir promote             # dry run: list read-only MCP tools worth allowing
gir promote --apply     # write them to ~/.claude/settings.json (with a backup)
gir promote --min-count 5 --min-projects 2 --apply
```

`gir promote` only considers **read-only MCP tools** that aren't already covered by the allowlist (directly or by a `mcp__<server>__*` wildcard). Bash, Read, Edit, and Write are skipped — they're already globally allowed, so promoting them is noise. Writes are never auto-allowed. `--apply` writes a timestamped `settings.json.gir-bak-*` backup before modifying anything, and makes no change when there's nothing new to add.

## What GIR records

One tally file per project, keyed by skeleton:

```
~/.config/gir/tallies/
  my-project.json
  other-repo.json
```

Each entry tracks the skeleton (generalized pattern or tool name), a read/write action type (used to filter MCP tools for promotion), the count, and the last concrete command seen. Consumers aggregate by skeleton, so a tool whose inferred read/write type changed over time still totals correctly.

Counts recorded before v0.4.0 (2026-07-16) are not comparable with later ones. Earlier versions only recorded a call when it matched an "ask" entry in nah's log, and that log stopped updating once nah was no longer wired as a hook, so older tallies undercount and skew toward whatever nah used to ask about. Treat them as noise when reading `gir stats` or choosing `gir promote` thresholds.

## Skeleton extraction

GIR generalizes specific Bash commands into reusable patterns so the tally accumulates meaningfully:

| Command | Skeleton |
|---------|----------|
| `git commit -m "fix typo"` | `^git\s+commit\b` |
| `kubectl get pods -n staging` | `^kubectl\s+get\s+pods\b` |
| `gh pr review 123 --approve` | `^gh\s+pr\s+review\b` |

MCP tools, Edit, Write, and Read key on the tool name (per-file paths aren't promotable and would explode the store).

## Decision log

GIR logs events to `~/.config/gir/decisions.jsonl` (size-capped, oldest lines dropped):

```json
{"ts":"2026-07-16T18:00:00Z","tool":"Bash","decision":"recorded","rule":"post:^git\\s+push\\b","command":"git push","duration_ms":2.1}
```

## Developing

```bash
cd ~/src/github.com/megadoomer-io/gir
uv sync --all-groups
make validate   # lint + typecheck + test
```

285 tests, 93% coverage. Requires Python 3.13+. No runtime dependencies.

## Architecture

- `gir-post-hook.py` — PostToolUse recorder (ungated usage tally)
- `gir-pre-hook.py` — PreToolUse prompt enrichment
- `src/gir/cli.py` — the `gir` command (`stats`, `promote`)
- `src/gir/promote.py` — promotion candidate selection
- `src/gir/settings.py` — read/write the Claude Code allowlist (wildcard-aware, backups)
- `src/gir/classify.py` — read/write intent heuristic for MCP tools
- `src/gir/tally.py` — per-project usage tally storage + cross-project aggregation
- `src/gir/enrich.py` — prompt-enrichment message formatting
- `src/gir/skeleton.py` — command skeleton extraction (shlex tokenization + subcommand depth)
- `src/gir/log.py` — JSON lines decision logging with size-based rotation
- `src/gir/learned.py`, `decompose.py`, `cleanup.py`, `relearn.py` — legacy learned-approval store and its maintenance tools

## History

GIR started as a PreToolUse permission firewall (v0.1.0), pivoted to a learning companion for [nah](https://github.com/manuelschipper/nah) (v0.2.0–v0.3.0), then dropped the nah coupling for the standalone recorder + promoter it is now (v0.4.0). See [docs/JOURNEY.md](docs/JOURNEY.md) for the full story.

## Named after

GIR from Invader Zim — the "security" robot who is hilariously bad at his job. Unlike the original GIR, this one actually works. Now he just takes notes and files the paperwork.
