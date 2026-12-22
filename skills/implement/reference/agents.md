# Reference: tiers and the planner/implementer loops (orchestrator side)

The planner's and implementer's own instructions — return contracts, brief shape,
self-critique, report shape — live in their agent definitions
(`implement-planner`, `implement-implementer`), so the orchestrator never loads them.
This file is only what the orchestrator does.

| Role | Who | Model / effort |
| --- | --- | --- |
| Orchestrator | the main session (Sonnet recommended: none of its work needs more; Opus here was half of each slice's measured cost) | session's |
| Planner | `subagent_type: "implement-planner"` | opus / medium (from its definition) |
| Implementer | `subagent_type: "implement-implementer"` | sonnet / medium (from its definition) |

Lane mode adds `implement-gatekeeper`, `implement-risk` and, where `autonomy.yaml` asks for
them, `implement-quality` (all sonnet) and `implement-second-review` (opus), all read-only and
spawned as `lane.md` says. The review roles (section 7) have their own types too:
`implement-review`, `implement-standards`, `implement-screenshots` and `implement-hand-check`
(all sonnet / medium).

If the skill was installed as a plugin, the types are `ai-sdlc:implement-planner` and
`ai-sdlc:implement-implementer` (and `ai-sdlc:implement-gatekeeper`, `ai-sdlc:implement-risk`, `ai-sdlc:implement-quality`, `ai-sdlc:implement-second-review`, `ai-sdlc:implement-review`,
`ai-sdlc:implement-standards`, `ai-sdlc:implement-screenshots`, `ai-sdlc:implement-hand-check`). If neither is listed among the available agent types,
stop and tell the user to run the `ai-sdlc` installer — don't improvise a planner from
`general-purpose`. Pass `model` only when the user asked for a stronger one (`opus` for the
implementer, `fable` for the planner) and say so.

## 1. Pick the tier

From the issue's Size (if any), its requirements and a quick look at how many areas it
touches. State the tier and why in one line; the user can override. Write it in `run.md`.

| Tier | Signals | Agents |
| --- | --- | --- |
| **Inline** | XS–M; one package/area; a neighbouring pattern to copy; no data-model, API-contract, migration, concurrency or security change | none |
| **Standard** | S–M across several areas, or no pattern to copy | planner + implementer |
| **Complex** | L+; new pattern; data-model or API-contract change; migrations; concurrency; security | planner + implementer |

Default to Inline whenever its signals hold. Inline keeps every gate (product decisions
asked, plan mode, approval, `/code-review`) and has no design check.

## 2. Spawn prompts — paths and a task, nothing else

Planner:
```
Run directory: <run dir>        Repo: <repo path> (<config.repo>, guard passed)
repo-context.md: <fresh|stale|missing>
monorepo_paths: <config.monorepo_paths>    branch_key: <config.branch_key>
Metrics: run.sh <skill>/scripts/run.sh    issue <n>    slice <slice>
Task: plan
```
Implementer:
```
Run directory: <run dir>        Repo: <repo path>    Branch: <branch> (checked out)
Metrics: run.sh <skill>/scripts/run.sh    issue <n>    slice <slice>
Harness: <harness>/scripts (slot <k>)      <- only with .claude/harness.config.json
Task: build brief.md
```
Follow-ups by `SendMessage` are just as short: `Task: answers` + the user's answers;
`Task: feedback` + the user's words; `Task: design-check`; `Task: revise-section` + the
implementer's `Blocked on` line. Never paste the issue, brief, diff or report — the agent
reads them from the run directory.

## 3. Plan loop

1. Spawn the planner — a **fresh one for each slice**, even when an earlier slice's planner
   is still reachable by `SendMessage`. A resumed planner re-writes its whole context to
   the cache (200–290k tokens in measured runs, about $1 each wake); a fresh one reads
   `run.md`, the earlier briefs and `repo-context.md` instead. On `QUESTIONS`, present them **in one round** per
   `reference/questions.md` (radio dialog for 1–4, one form for more), keeping the planner's
   context lines. Write the round as records first; when its page is due (`explainer`,
   "The explainer page" there: with `Explain Q<k>` blocks it always is), make and publish it
   (every question of the round, not only the explained ones) and link it, then ask. The same
   holds for every later round in the run: product decisions left in the brief, questions
   from the code review, gaps in a design. Record the answers in `run.md` and `SendMessage` them to the **same**
   planner.
2. On `BRIEF`, put any **Product decision** not already answered to the user the same way
   (usually none, since the planner asks them with its questions). Rejected → back to the
   planner; "your call" → the default, recorded as deferred. Record each in `run.md`.
   Approving a brief is not an answer to a decision inside it.
   **Confirmations need no planner.** When the user confirms the brief's defaults as
   written ("all a"), record that in `run.md` (Product decisions, with the date) and stop
   there: `run.md` is authoritative and the brief need not say it. `SendMessage` the
   planner only when an answer changes the brief.
3. Enter plan mode and present a **short plan** (about 25 lines at most): the planner's
   summary, the confirmed decisions, docs to update, and the path of `brief.md`. Never
   paste or rewrite the brief: each plan-mode round echoes the whole plan back into
   context.
   Feedback → `SendMessage` (`Task: feedback`); show only the planner's account of what
   changed. Repeat until approved; then set the brief's status in `run.md`.

## 4. Build

Spawn the implementer once the plan is approved (which, in the full flow, is the go-ahead
to build: no second prompt), the board item has moved and the branch exists (`build.md`). Don't read files or watch its work meanwhile.

## 5. Build loop

- **DONE** → check the claim against `git diff --stat` (where a file surprises you,
  `git diff -- <that file>` only; never the whole diff); the report is a claim, not proof. Read `report.md` for the acceptance-criteria and
  failing-check lines (if the implementer wrote none, its reply is the report: take them
  from there). Its verification covers only what it changed; the full set is yours, once,
  on the final code (`build.md` step 11). An **ASSUMED** pre-existing failure must be proven before the PR says
  so: run it on a clean checkout of the default branch (a throwaway `git worktree` outside
  the repo, short path on Windows, removed afterwards). Record the proof under Known
  failing checks in `repo-context.md` so no later run repeats it. CI being green proves
  nothing if CI doesn't run that check.
- **BLOCKED, plan wrong** → `SendMessage` the planner (`Task: revise-section` + the
  `Blocked on` line); show the user what changed and get approval (it's a plan change);
  then `SendMessage` the implementer to continue.
- **BLOCKED, only the user knows** → ask, record in `run.md`, `SendMessage` the implementer.
- **Review fixes and follow-ups** → `SendMessage` the same implementer, collected into one
  round (`build.md` step 9).
- **Escalating** — only after the same implementer failed twice on one step *with a correct
  brief*: ask the user before re-running that step with `model: "opus"`.

## 6. Design check — by exception

Run only if the implementer reported a deviation, the diff touched files the brief didn't
list, a Risks stop condition was hit, or the user asks. Never for Inline; skip it for a
clean build.

`SendMessage` the original planner `Task: design-check`. It reads the diff and `report.md`
itself — don't send them. Verdicts: `ACCEPT` → continue; `REVISE` → forward its file-level
corrections to the implementer, then check again; `REPLAN` → the planner has updated
`brief.md`; show the user the changed sections, get approval, `SendMessage` the
implementer, check again. Tell the user each round's verdict in one line and log it in
`run.md`. **Cap: three rounds**, then bring the user the open objections, the
implementer's position and the diff stat, and let them decide.

## 7. Review and hand checks — in subagents

All produce large output (a full diff; page snapshots and screenshots) that would
otherwise stay in the orchestrator's context and be re-read on every later call. Each has
its own agent type (its instructions live in the definition), so its role in the usage
ledger and in Bridge is the type, not a guess from a description.

Name them `Standards review #<n> <slice>`, `Code review #<n> <slice>`,
`Screenshots #<n> <slice>` and `Hand check #<n> <slice>` (the usage ledger counts them as
`review`). The prompt is `Repo / Run directory / Task`:
```
Repo: <repo path> (branch <branch>, uncommitted build)    Run directory: <run dir>
Task: <the line below>
```

- **Standards check** (only with `.claude/standards.config.json`; `build.md` step 8):
  `subagent_type: "implement-standards"`. Task: `check`.
- **Screenshots** (only with `.claude/screenshots.config.json`; `build.md` step 12):
  `subagent_type: "implement-screenshots"`. Task: `capture`.
- **Code review:** `subagent_type: "implement-review"`. Task: `review at <effort>`.
- **Hand check** (when the repo or the user asks for one): **one**, after the review fixes
  (`build.md` step 10). `subagent_type: "implement-hand-check"`. Add to the prompt the URL
  or app, the accounts or where they are recorded (never a password), a **short numbered
  list covering only what the change adds or alters**, and a time limit other than the 20
  minutes only when the user sets one. It replies `PASS|FAIL|BLOCKED|NOT CHECKED` per check
  plus one line of evidence each, then one line `Runtime errors: <count>` (emit it as
  `checks check=hand runtime_errors=<k>`, `reference/metrics.md`). If it needs the user (a
  sign-in, a second device), it returns `BLOCKED` and you ask the user. Don't start another
  round to cover what was not checked unless the user asks.

A missing type: same rule as above — stop and tell the user to re-run the installer (agents
are copied, so re-install after an update); never fall back to `general-purpose`.

## No `SendMessage`, or a new session

Spawn a fresh agent with the same short prompt and task. It starts from the run directory,
so the hand-off costs a read of the files, not a re-exploration.
