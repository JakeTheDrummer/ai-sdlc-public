# Reference: the ledgers in detail

For the owner's questions about the numbers, and for changing the scripts. A run doesn't
need this file: what a run records, and when, is in `reference/usage.md` (marks and
collection) and `reference/metrics.md` (events and decisions).

## Token usage (`usage.py`)

### How calls are attributed

- A slice's window runs from its first mark to the next slice's first mark (or now).
- **Orchestrator** (main session): calls on the slice's branch, plus calls on the default
  branch inside the window in a session that marked the slice.
- **Subagents**: calls inside the window from subagents of those sessions, unless the
  subagent's description names a different issue. Roles come from the agent type
  (`implement-planner`, `implement-implementer`); code-review and hand-check agents count
  as `review`.
- Each API response is written to the transcript once per content block. Calls are counted
  once per request id, otherwise totals come out two to three times too high.

### What is written

- `<root>/usage.csv` (per repo) and `<IMPLEMENT_HOME>/usage-all.csv` (every repo): one row per
  slice. Columns: issue, slice, branch, PR, skill version and sha, Claude Code version,
  start/end/wall time, user turns, questions asked, orchestrator code edits after the
  implementer started, commits, files, +/- lines, test files; per role: model, calls, input,
  output, cache read, cache write, cost; totals.
- `<n>/usage/<slice>.json`: context size per role (median and max), cost by stage and role,
  and the 25 biggest context additions (tool, file or command word, tokens added, and
  *carried* tokens: tokens added times the calls that re-read them).
- `<n>/usage/<slice>.calls.tsv`: one line per API call (time, role, model, stage, tokens,
  cost, the tools whose results it read).

No message text, tool output or full command is copied: only token counts, models,
timestamps, branches, tool names and the file path or first command word a tool used. Once a
slice is collected, its transcripts can be deleted.

### Cost

`scripts/prices.json` holds per-model rates (dated). Cost is recomputed from it on every
`collect`, so update the file when prices change and re-collect or backfill. On a
subscription plan the figure is an API-equivalent estimate, not a bill.

A model missing from the file counts as $0, so `collect`, `director`, `report` and `rollup`
print a warning that names it. Add its rates, then re-collect the slices that used it (and
re-run `usage director` for director sessions) while their transcripts still exist: saved
rows keep the old cost until then. Fast mode's higher rates are not counted.

### Reports and backfill

```sh
REPO=<repo> bash <skill>/scripts/run.sh usage report --repo <repo> [--out usage-report.md]
REPO=<repo> bash <skill>/scripts/run.sh usage backfill --repo <repo> --issue <n> --branch-prefix feat/<key>- [--since 2026-11-01]
```

The report shows each slice, medians per skill version, cost by stage and role, and the
biggest carried context additions across slices. Backfill handles runs that had no marks: it finds
slices from branch names and splits the time between them (rows are flagged approximate).
Transcripts may already be gone for old runs (Claude Code's `cleanupPeriodDays`).

### Metrics columns and the dashboard's data

`collect` also fills the decision, iteration and quality columns from `events.jsonl` and
`decisions.csv` (`reference/metrics.md`); rows from before events existed leave them blank.

```sh
REPO=<repo> bash <skill>/scripts/run.sh usage rollup --out <dir> [--repo <repo>]
```

writes `slices.csv` (every slice, metric columns refreshed from the events), `director.csv`
(the director's own rows, below), `decisions.csv`,
`events.csv` (one row per event, extra keys as JSON in `detail`), `goals.csv` and `lanes.csv`
(from `/deliver`'s state), and `images.csv` (each kept picture's local file and a caption
from its name). The `deliver` skill's `reference/dashboard.md` publishes them.

### The `/deliver` director's own usage

The director session is never a slice. It registers itself (`run.sh director-session
<goal>`, `<root>/deliver/director-sessions.tsv`), so `collect` and `backfill` leave its
main-session calls out of every slice, and its usage is collected on its own:

```sh
REPO=<repo> bash <skill>/scripts/run.sh usage director --repo <repo> [--goal <id>]          # this session
REPO=<repo> bash <skill>/scripts/run.sh usage director --repo <repo> --transcript <file.jsonl>  # backfill
REPO=<repo> bash <skill>/scripts/run.sh usage context [--limit <tokens>]                     # context now
```

`director` writes one row per session and UTC day (`kind=director`; goal, model, calls,
tokens, cost, median/largest/latest context, subagent calls that name no issue) to
`<root>/director.csv` and `<IMPLEMENT_HOME>/director-all.csv`, replacing that session's rows;
`rollup` copies them to `director.csv` and `report` adds a Director section. `context` prints
`context <tokens> limit <n> ok|over` from the session's latest call (the `deliver` skill's
hand-over, `reference/state.md`).

### Filling in slices collected earlier

```sh
REPO=<repo> bash <skill>/scripts/run.sh usage enrich --repo <repo> [--all]
```

Run from the repo's checkout. For each slice already in `usage.csv` it adds what GitHub and
the run folder can still tell: issue and PR titles and links, the one-line summary, the
added-line metrics, and pictures kept from the run's `shots*` folders made during the slice.
Cost, time and token columns are never changed. Without `--all` it skips slices that already
have a title and summary. Decisions, review findings, warnings and runtime errors are not
filled in for old slices: they were never recorded.

### Missing rows

```sh
REPO=<repo> bash <skill>/scripts/run.sh usage audit --repo <repo>
```

Lists the run folders that have no ledger row, why, and the command that recovers each (run
from the repo's checkout, while Claude Code still keeps the transcripts):

- **no marks** (the run never called `run.sh mark`, e.g. a parent session drove it) →
  `backfill --branch-prefix <prefix>`, with the prefix taken from the issue's own PRs;
- **marks too sparse** (only a `plan` or `pr` mark on the default branch) → `backfill` as
  above. `collect` refuses such a window, because it cannot tell the slice's calls from the
  rest of the default branch's; `--force` overrides;
- **marked but never collected** → `collect`;
- **nothing to recover** → no PR or slice branch exists for the issue (a spike, an abandoned
  plan).

Backfilled rows are flagged `approx`. Ask the owner before running any of them: they write
the ledger.

## The slice's row: what `usage.py collect` adds


Which calls count: those of the sessions that marked the slice (`usage-marks.tsv`'s `session`)
and of this repo's own sessions on the slice branch. A marking session is read wherever its
transcript is stored, so a lane the desktop app started in another repo's worktree (it then
moved to this checkout) still counts; its calls carry that other checkout's branch, so the
marks' window alone decides for them. When `collect` writes nothing for a slice it says why.
Tests: `python -m unittest discover -s skills/implement/scripts/tests`.

`auto_decisions`, `owner_decisions`, `owner_wait_min`, `parked_min`, `plan_rounds`,
`design_rounds`, `blocks`, `review_rounds`, `model_escalations`, `standards_new`,
`review_confirmed`, `review_plausible`, `checks_first_pass`, `screenshot_diffs`,
`merge_route`, `goal`, `lane`, `warnings`, `warnings_new`, `runtime_errors`, and
`goal_uid` (the last column). Rows collected before events existed leave them blank.

From GitHub and the run folder (also for old slices, with `usage.py enrich`):

| Column | From |
| --- | --- |
| `issue_title`, `issue_url`, `parent` | `gh issue view` (`parent` from its `Part of: #n` line) |
| `pr_title`, `pr_url`, `summary` | `gh pr view`; `summary` is the first sentence under the PR's `## Summary` or `## What`, else the title |
| `suppressions_added` | added lines that opt out of a check: `eslint-disable`, `@ts-ignore`, `@ts-expect-error`, `#pragma warning disable`, `SuppressMessage`, `noqa`, `type: ignore`, `NOSONAR`, `@Suppress`, `nolint`, coverage ignores… |
| `todos_added` | added lines with `TODO`, `FIXME`, `HACK` or `XXX` as a word |
| `tests_added` | added test cases (`it(`, `test(`, `[Fact]`, `[Theory]`, `def test_`, `@Test`, …) in test files |
| `test_line_share` | added lines in test files ÷ all added lines |
| `images` | pictures kept in `<run>/usage/<slice>-img/` (up to 6): from the `screenshots` event's `dir` (a Git Bash `/c/...` path is read as `C:/...` on Windows), else the run's `shots*` or `screenshots*` folders, files made during the slice; design references (`*-design.png`, `*-mockup.png`, or files in a `design/` folder) are never kept, so the pictures show what was built |

Added lines only, from `gh pr diff` (or `git diff origin/<base>...<branch>` before a PR).
A repo adds patterns in `implement.config.json`: `"metrics": {"suppression_patterns": [...],
"todo_patterns": [...], "test_patterns": [...], "warning_patterns": [...],
"runtime_error_patterns": [...]}` (regular expressions; the last two are passed to `scan`).
`usage.py rollup --out <dir>` writes the dashboard's data (`reference/usage.md`).

## `run.json` — the run's fields for machines

Bridge reads `run.json` instead of parsing `run.md`'s Markdown. `run.md` stays the ledger
for people and agents; `run.json` is a copy of what run.sh knows, written by the same call
that updates `run.md`'s State.

- **Who writes it.** Only `run.sh`, never an agent or a hand edit. It prints a dot-file
  temporary file in the same folder, then renames it over `run.json` (a reader never sees
  half a file), under a `mkdir` lock folder per file. `.run*.json.tmp.*` and
  `.run*.json.lock` are transient: readers ignore dot-files.
- **Where.** `<root>/<n>/run.json` for an issue done in one PR; `<root>/<n>/run-<slice>.json`
  for each slice of a split one.
- **Which step writes which field.**

  | Step | Fields |
  | --- | --- |
  | `begin <n> <slice> <stage>` | `stage`, `stageSince`, `mode` (`ROLE=lane` → lane), `goal` (`--goal`), the calling session in `sessions`; `outcome` back to null unless `done`; at `plan`, or while one is null, `issue` (title, url, type) from GitHub |
  | `begin … build` | also `branch`, `worktree` (from git) and `slot` (`--slot`) |
  | `park` / `unpark` | `parked` (`unpark` also clears an outcome `parked`) |
  | `pr-opened` | `pr {number, draft}`, `stage` pr |
  | `merged` | `stage` merged, `outcome` done |
  | `lane-end <parked\|failed>` | `outcome` |
  | `set <field> <value>` | any other field Bridge shows (`gh pr ready` → `pr.draft false`) |

  `schema`, `writer`, `repo`, `issue.number`, `slice` and `updatedAt` are written on every
  write. The issue type comes from GitHub's Type field (Feature, Bug, Task), else the first
  of the labels `bug`, `enhancement`, `chore`; the title is never read for it.
- **The schema** is `skills/implement/schema/run.schema.json`, with example files in
  `schema/examples/`; the tests validate them and every file run.sh writes. A reader refuses
  a `schema` above the number it knows.
- **Older runs.** The first time run.sh touches a run that has no `run.json`, it fills one in
  from `run.md`, `usage-marks.tsv` and `events.jsonl`; `run.sh manifest --all` does that for
  every run under the root once. That is the only place `run.md` is parsed. A `run.md` that
  someone edits by hand never reaches an existing `run.json`: use `run.sh set`.
