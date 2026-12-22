# `/implement` — issue to pull request

Takes a feature or bug from idea to pull request, stopping for your confirmation at every
gate. Repo-agnostic: each repo describes itself in `.claude/implement.config.json`, and the
skill refuses to run if the repo's remote doesn't match that file.

## Usage

```
/implement <issue URL | #n | brief.md>   full flow (resumes where the last run stopped)
/implement prepare <brief.md>            raise a well-formed issue on the board
/implement prepare --breakdown <file>   raise a /pm breakdown (parent and children) in one pass
/implement plan <issue>                  clarify and agree a plan (plan mode)
/implement build <issue>                 board → doing, branch, implement, verify, review
/implement pr <issue>                    commit, push, open a PR that closes the issue
/implement status <issue>                show where the run is
```

## How a run works

| Stage | Who does the work |
| --- | --- |
| prepare | the main session: issue body, board fields (via `scripts/gh-project.sh`) |
| plan | **Inline** for small patterned work; otherwise the `implement-planner` agent (opus, medium) writes `brief.md` |
| build | Inline, or the `implement-implementer` agent (sonnet, medium) builds from `brief.md`, running only the checks for what it changed; the planner design-checks only by exception; then docs, the [`/standards`](../standards/README.md) check where the repo has its config, `/code-review`, one fix round, one short hand check where asked for, and the full check set once on the final code, then [`/screenshots`](../screenshots/README.md) of the areas the change touches, beside their designs, where the repo has its config |
| pr | the main session: Conventional Commit, push, PR with `Closes #n`, and the screenshots posted on it |

Run it from a **Sonnet** session where you can; the orchestrating needs no more. Start each
slice in a **fresh session** (`/implement <n>` resumes from `run.md`): in measured runs the
orchestrator's carried context was half of each slice's cost. Code review and browser hand
checks run in Sonnet subagents, and each slice gets a fresh planner.

## The shared run context

Every agent in a run reads the same files instead of rediscovering them, and the files
outlive the session (`scripts/run.sh`; details in `reference/context.md`):

```
~/.claude/implement/<owner>/<repo>/
  repo-context.md     commands, layout, conventions, invariants, known failing checks (across runs)
  board.tsv           board field/option ids, looked up once (across runs)
  <issue>/run.md      issue body (fetched once), tier, branch, decisions, log
  <issue>/run.json    the same fields for machines (Bridge); run-<slice>.json per slice
  <issue>/brief.md    the plan of record (every tier), shown whole on the ticket page before approval
  <issue>/report.md   the implementer's latest report
  <issue>/usage-marks.tsv, usage/   when each stage started; token usage per slice
  <issue>/ticket/     the ticket page and where it is published (with ticket_page on, and for every plan approval)
  usage.csv           one row per slice: tokens and estimated cost per role (across runs)
```

What this saves, per run:
- **The issue** is fetched once and read from `run.md`; it is never pasted into prompts.
- **The repo's docs** (commands, conventions) are digested once into `repo-context.md`,
  refreshed only when their sources change, instead of being re-read by every agent.
- **Proven pre-existing failures** are recorded once, not re-proven on every build.
- **Agent contracts** live in the agent definitions, so the orchestrator never loads them;
  spawn prompts and follow-ups carry paths and a task only.
- **The design check** reads the diff itself rather than having it pasted through the
  orchestrator.
- **The board** is read once per repo (`board.tsv`) instead of twice per field set.
- **A new session** resumes from `run.md` and `brief.md` without re-planning.

## Token usage per slice

Each slice's tokens and estimated cost per role (orchestrator, planner, implementer,
review) are read from Claude Code's transcripts when its PR opens, and logged with the skill
version so versions can be compared over time:

```sh
REPO=<owner/repo> bash scripts/run.sh usage report --repo <owner/repo>
```

The report also ranks the tool results that cost most to keep in context (the reads to
shrink). Details, attribution rules and backfill: [`reference/ledger.md`](reference/ledger.md).
Needs Python 3.9+; without it collection is skipped and the run carries on.

Nothing is written into the repo, so there is nothing to ignore. Delete a run's folder to
start it again; delete `repo-context.md` to force a fresh digest.

## Per-repo setup

`.claude/implement.config.json` at the repo root — schema and field notes in
[`reference/config.md`](reference/config.md). Commit it; it is config, not skill logic.

## Requirements

- `gh`, authenticated with the `project` scope (`gh auth refresh -s project,read:project`).
  No `jq` needed. A GitHub MCP server is used first when the session has one.
- Python 3.9+: token-usage collection (`scripts/usage.py`, optional) and, in lanes and for
  `/deliver`, owner question records (`scripts/questions.py`, required there).
- `git` and `bash` (Git Bash on Windows).
- The `implement-planner` and `implement-implementer` agents, installed by the repo's
  `install.sh` (or the plugin).

## Layout

```
skills/implement/
├── SKILL.md            router: config, guard, run context, tiers, conventions, gates
├── reference/
│   ├── context.md      the shared run context: files, who writes what, resuming
│   ├── agents.md       tiers, spawn prompts, plan/build/design-check loops (orchestrator side)
│   ├── prepare.md · plan.md · build.md · pr.md    the four stages
│   ├── questions.md    asking: one round, each question a record with its own context, pros and cons, answered by clicking
│   ├── ticket-page.md  the ticket page: what a ticket delivers and how it is understood, republished at each stage
│   ├── usage.md        token usage per slice: marks and collection
│   ├── ledger.md       the ledgers in detail: attribution, columns, reports, backfill, run.json
│   ├── docs.md         keeping config.docs.files current, and numbered entries unique across branches
│   ├── project.md      the board: tools and commands
│   └── config.md       implement.config.json schema
└── scripts/
    ├── run.sh          run directory paths, run.md seeding, digest freshness, usage marks, run.json
    ├── usage.py        token usage per slice from transcripts; report (Python 3)
    ├── questions.py    owner question records: check, render (run.md, inbox, GitHub, dialog, form), answer
    ├── explain.py      the explainer page for a round of questions
    ├── ticket.py       the ticket page, made from run.md, brief.md and run.json
    ├── doc_numbers.py  numbered doc entries (decisions, questions) unique across branches: next, check
    ├── decision_pages.py  a page for each decision, its rule at the top and its history kept: check
    ├── prices.json     per-model rates for the cost estimate (dated)
    └── gh-project.sh   board ids by name, cached; add, set, item-for-issue
schema/                 run.schema.json (the run.json contract) and examples/
agents/                 (repo root)
├── implement-planner.md       brief contract, self-critique, design check
├── implement-implementer.md   build rules, report contract
└── implement-review.md, implement-standards.md, implement-screenshots.md, implement-hand-check.md
                               the review and hand-check subagents (reference/agents.md section 7)
```
