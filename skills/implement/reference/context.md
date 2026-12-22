# Reference: the shared run context

Multi-agent runs got expensive because every agent rebuilt the same picture: the planner
re-read the repo's docs to find the commands, the implementer re-read them again, a resumed
or fresh agent re-explored from scratch, and the orchestrator pasted issues, briefs and
diffs into prompts (paying for them twice). The fix is one set of files per repo and per
issue that every agent reads, outside the repo and outside any one session.

## Layout

`scripts/run.sh` owns the paths (`REPO=<config.repo>`; root defaults to
`~/.claude/implement/<owner>/<name>/`, override with `IMPLEMENT_HOME`):

```
<root>/
  repo-context.md   per repo, across runs   planner writes; everyone reads
  board.tsv         per repo, across runs   gh-project.sh writes (CACHE=<root>/board.tsv)
  <n>/run.md        per issue               orchestrator owns; agents append to Log
  <n>/brief.md      per issue               planner writes; implementer reads
  <n>/report.md     per issue               implementer writes; orchestrator/planner read
  <n>/run.json      per issue               run.sh writes (the run's fields for machines)
  <n>/run-<slice>.json  per slice of a split issue   run.sh writes (instead of run.json)
  <n>/usage-marks.tsv  per issue            run.sh mark appends (when each stage started)
  <n>/ticket/       per issue               the ticket page (ticket.py; index.html, page.json)
  <n>/usage/<slice>.*  per slice            usage.py writes (summary + per-call log)
  usage.csv         per repo, across runs   usage.py upserts one row per slice
```

Token usage: `reference/usage.md`; the ledgers in detail: `reference/ledger.md`.

Nothing is written into the repo, so nothing needs ignoring, and a run survives a closed
session, a new machine session or a fresh sub-agent.

## `repo-context.md` — the repo digest

The planner writes it the first time (`context-status` → `missing`) and refreshes it when
its sources change (`stale`: the last commit touching the files it lists under `sources`
differs from its `basis`). Shape and limits are in the planner's agent definition: exact
commands, layout, conventions with an exemplar file each, invariants, a docs map, and
**known failing checks with proof** — so "is this failure pre-existing?" is answered once,
not on every build.

The orchestrator may also add a line under **Known failing checks** after proving one on a
clean default branch (`agents.md` §5), and under **Conventions** when a review taught the
run something every later run should know. Keep it short; it is read on every run.

**Inline runs** read it too: a fresh digest replaces re-reading the repo's development docs.
If it is missing and the run is Inline, don't spawn a planner just to write it; work as
before and leave it missing.

## `run.md` — the run ledger

Seeded by `run.sh issue <n>`. The orchestrator fills it as the run moves:

| Moment | Write |
| --- | --- |
| plan starts | Issue section: title, url, body verbatim (one `gh issue view`); Tier (`run.sh begin … plan` sets `Stage`) |
| user answers a product decision | Product decisions: decision → answer (confirmed / deferred), date |
| brief approved | Brief status: approved, date |
| build starts | Branch, Board item, agent names (`run.sh begin … build` sets `Stage`) |
| each design-check round, verification, block | one Log line |
| pr opened | the PR URL in Log (`run.sh pr-opened` sets `Stage: pr`) |

Agents read it instead of being told the issue in their prompt. Product decisions recorded
here are the only ones a brief or doc may call confirmed.

## `run.json` — the run's fields for machines

A copy of what `run.sh` knows, for Bridge, written by the same calls that update `run.md`'s
State. Only `run.sh` writes it, never an agent or a hand edit: a field no step sets (e.g.
`gh pr ready` → `pr.draft false`) goes through `run.sh set <n> <slice> <field> <value>`.
Which step writes which field, and the schema: `reference/ledger.md`.

## Resuming

At Step 0, if `run.md` shows progress, continue from the recorded stage. An approved brief
is not re-planned. Agent names in `run.md` are only usable within the session that spawned
them; in a new session spawn a fresh agent with the same task and the run directory — it
starts from the files, which is the point.
