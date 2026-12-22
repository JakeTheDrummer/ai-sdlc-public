---
name: implement
description: Use when the user wants to take a feature or bug from idea to pull request in a repo that has a `.claude/implement.config.json` — raising or enriching a GitHub issue, planning an implementation, writing the code on a branch, and opening a PR that closes the issue. Handles that repo's GitHub Project (adding items, setting Status/Area/Size/tags per its config), Conventional-Commit branches off the repo's own default branch, and the standard confirm-at-each-gate playbook. Sub-commands: prepare, plan, build, pr, status. Not for design-only work. Generic across repos — refuses to run in a repo whose remote doesn't match its config, so it never acts on the wrong repo's board.
version: 2.33.0
user-invocable: true
argument-hint: "[prepare [--breakdown]|plan|build|pr|status] [issue URL / #number / path to markdown brief or /pm breakdown] [--lane [--slot k] [--goal id]]"
license: Apache 2.0
allowed-tools:
  - Bash(gh issue *)
  - Bash(gh pr *)
  - Bash(gh project *)
  - Bash(gh api *)
  - Bash(gh repo view *)
  - Bash(gh auth status)
  - Bash(git *)
  - Bash(bash *gh-project.sh*)
  - Bash(bash *run.sh*)
  - Bash(python *breakdown.py*)
  - Bash(python3 *breakdown.py*)
  - Bash(python *explain.py*)
  - Bash(python3 *explain.py*)
  - Bash(python *ticket.py*)
  - Bash(python3 *ticket.py*)
  - Bash(python *doc_numbers.py*)
  - Bash(python3 *doc_numbers.py*)
  - Bash(python *decision_pages.py*)
  - Bash(python3 *decision_pages.py*)
  - Read
  - Write
  - Edit
  - Agent
  - SendMessage
---

The issue-to-PR playbook: a GitHub issue (URL or `#n`) or a Markdown brief becomes a
well-formed issue, an agreed plan, a branch and a PR that closes the issue, with the user's
confirmation at every gate. Repo-agnostic: every repo, board, branch key and field comes from
the repo's `.claude/implement.config.json`. `<skill>` is this skill's base directory.

## Step 0 — every invocation

1. **Config.** Read `.claude/implement.config.json`. Missing → stop and offer to scaffold it
   (`reference/config.md`); never invent board values.
2. **Guard.** `gh repo view --json nameWithOwner -q .nameWithOwner` must **exactly** equal
   `config.repo`, else stop. No fallback; never skip it.
3. **Board.** `config.project_number`; if null, discover it (`reference/project.md`) and ask
   when there are several. Never auto-pick.
4. **Run context.** With an issue: `REPO=<config.repo> bash <skill>/scripts/run.sh issue <n> --load`
   (the run directory; `--load` fills `run.md`'s Issue section from GitHub once) and `… run.sh context-status` (the repo digest). Read `run.md`; earlier
   progress there → **resume from it** and say so in one line; never re-plan approved work.
5. **Cost note** (once, one line, never blocking; not in a lane): on Opus or Fable, say Sonnet
   is enough to orchestrate (the planner stays on Opus); after other work in this session,
   suggest a fresh one (`run.md` resumes it).

## Routing

| Input | Run |
| --- | --- |
| `prepare` + brief (path or pasted) | `reference/prepare.md` |
| `prepare --breakdown <file>` (a `/pm` breakdown) | `reference/prepare.md`, "From a `/pm` breakdown": every ticket raised in one pass, one approval |
| `plan` + issue | `reference/plan.md` |
| `build` + issue | `reference/build.md` |
| `pr` + issue | `reference/pr.md` |
| `status` + issue | `run.md`'s State and last log lines; change nothing |
| issue, no sub-command | full flow from plan (or where `run.md` stopped) |
| brief, no sub-command | full flow from prepare |
| issue + `--lane` | the full flow **unattended**: also `reference/lane.md`, whose gates replace every confirmation here |

Read `reference/agents.md` (tiers, spawn prompts, loops) before `plan` or `build`.

**Full flow:** prepare (only without an issue) → plan → build → pr, each a hard gate: stop
for explicit confirmation before the next, and never skip one to save time. **Approving the plan is the confirmation to
build** (it names the board move and branch); never ask a gate twice.

**Lane mode** (`--lane`, normally from `/deliver`) changes only who approves:
`implement-gatekeeper` approves plans within `.claude/product/autonomy.yaml`,
`implement-risk` decides whether a PR may merge without the owner, and anything only the
owner can settle parks the lane, even when the owner is typing in its session.

## How a run stays cheap

A run's knowledge lives in files every agent reads (`reference/context.md`):
`repo-context.md` (per repo), `run.md` (the ledger: issue fetched once, tier, branch,
decisions, log), `brief.md` (plan of record), `report.md`, `board.tsv`.

- **Tier:** Inline (the main session plans and builds; the default whenever XS–M, one area,
  a pattern to copy, no data-model/contract/migration/concurrency/security change),
  Standard or Complex (`implement-planner` writes the brief, `implement-implementer` builds
  it). Effort `medium`; `high` or `fable` only when the user asks (`reference/agents.md` §1).
- **Spawn prompts carry paths and a task,** never pasted issues, briefs, diffs or reports.
  One planner per slice, reused by `SendMessage`; a new slice gets a fresh one. Don't wake a
  planner only to record confirmations: write them in `run.md` yourself.
- **Keep big output out of the main session:** `git diff --stat`, never the full diff;
  review and hand checks run in subagents that return findings (`reference/agents.md` §7);
  show plans as summaries and paths. Don't read code to plan when a planner exists, don't
  watch the implementer, and read only the parts of `brief.md` / `report.md` you need.
- **Keep `run.md` current** at each gate (stage, branch, item, decisions, one log line).
- **Records are required in every run**, also one a parent session drives: the stage
  marks, events and decisions (`run.sh begin` / `emit` / `decision`, `reference/metrics.md`)
  and `run.sh usage collect` after the PR (`reference/usage.md`). A run without marks has
  no ledger row until it is backfilled.
- **One session per slice.** After a slice's PR, the next slice starts in a new session.
- **The ticket page** (`config.ticket_page: on`; `reference/ticket-page.md`): a private page
  saying what the ticket delivers and how it is understood, re-made by the bundled `run.sh`
  steps. When one prints `ticket page: re-made`, a session with the artifacts tools publishes
  it (three calls, same link each time); a lane without them leaves it to the director. It
  shows the design, the brief's diagrams and the build beside its design; with
  `config.humanize_skill`, its own words go through that skill first, in a subagent. Its
  link goes in `run.md`, the report and `/deliver`'s lines, never on GitHub.
- **No plan approval without the plan on a page** (`reference/ticket-page.md`, "The plan for
  approval"; whatever `ticket_page` says): every ask to approve a plan comes after
  `run.sh plan-page <n>` is published and linked, and carries that link; `run.sh plan-check
  <n>` refuses while the page is missing or older than `brief.md`. Inline plans are written to
  `brief.md` before the ask too. A path to `brief.md` is never the plan shown.

## Conventions (all from `config`)

- **Branches:** `feat|fix|chore/<config.branch_key>-<n>` from an up-to-date
  `origin/<config.default_branch>`, `--no-track`, unless the user names another base.
- **Commits:** Conventional Commits; scope from the issue's area-like field in
  `config.select_fields`, else the module touched.
- **PRs:** target `config.default_branch`; `Closes #<n>` on the final or only PR, `Refs #<n>`
  on an earlier slice; the title mirrors the commit.
- **Board:** `config.project_number`; `config.iteration` only if non-null; each
  `config.select_fields` entry when classifying; `config.labels` only if non-empty. Discover
  Status names at runtime. Mutations through `scripts/gh-project.sh` (with `OWNER`,
  `PROJECT_NUMBER`, `CACHE`); GitHub MCP tools first if present, else `gh`.
- **Optional per repo, skipped silently when absent:** `config.docs.files` (checked in build,
  `reference/docs.md`); `.claude/standards.config.json` (every brief and build follows its
  rules; checked before code review, `reference/build.md` step 8);
  `.claude/screenshots.config.json` (a visible change is photographed, only the areas it
  touches, `build.md` step 12, posted on the PR, `pr.md` step 7).

## Gates and safety

- Ask before every state change (issue, board move, branch, commit, push, PR); one
  confirmation covers what it named.
- **Stop as few times as possible:** one round of questions per gate, everything due in it,
  each question with its own context and pros and cons per option, as a radio dialog or one
  form, never letters to type (`reference/questions.md`). **The page first:** every question
  is a record, whoever raises it (the planner, you after the brief, a code-review finding, a
  design gap), and a round whose explainer page is due (`explainer` in the config; `auto`:
  architecture, data, security, visible behaviour, code-bound) is made, published and
  linked before the dialog or form is shown: `render --as ask|form` refuses it until then
  (same file, "Putting them to the user", "The explainer page").
- **Check once:** targeted checks while building, one review fix round, one short hand
  check, then the full set once on the final code (`reference/build.md` steps 5–11). A lane
  has every review read the build side by side before that full set (`reference/lane.md`).
- **Product decisions belong to the user.** Nothing is "decided" or "confirmed with the
  product owner" unless the user answered it in chat; approving a long plan is not an answer
  to a decision inside it. Record answers in `run.md`. Only what `autonomy.yaml` delegates
  (`principles`, `decide_and_report`) is taken by the agent, listed under **Decided for
  you**, never as the user's answer.
- Never force-push, commit to the default branch, or merge unless asked. Never widen scope
  past this repo's config, or borrow a value from another repo's config or run directory.
