---
name: harness
description: Use to let several agent lanes (worktrees) build and test one repo at the same time without colliding - each lane gets its own slot (ports, database, prefixes, test users) and heavy jobs (test suites, builds, end-to-end runs) share one CPU and memory budget instead of a single lock - and to add a daily scheduled CI run. Reads `.claude/harness.config.json` (offers to scaffold it) and this machine's own settings, kept outside the repo. Sub-commands - setup, status, run, ci. Repo-agnostic. Used by /implement and /deliver; not for deploying or for CI per pull request.
version: 1.1.0
user-invocable: true
argument-hint: "[setup|status|run <job> -- <command>|ci]"
license: Apache 2.0
allowed-tools:
  - Bash(bash *slot.sh*)
  - Bash(bash *budget.sh*)
  - Bash(python *machine.py*)
  - Bash(git *)
  - Read
  - Write
  - Edit
---

Isolation for parallel lanes on one machine, configured per repo. A **slot** gives a lane
(a worktree) its own ports, database or schema, key prefixes, storage bucket and test users,
written to `<worktree>/.env.lane`. A **budget** lets heavy jobs from every lane run at once
while their CPU and memory weights fit. Integration tests keep their own Testcontainers.

`<skill>` below is this skill's base directory. Scripts need `REPO=<owner/name>` (from
`.claude/implement.config.json`'s `repo`, else `gh repo view --json nameWithOwner`). State
lives outside the repo, under `<IMPLEMENT_HOME>/<owner>/<name>/harness/`
(`IMPLEMENT_HOME` defaults to `~/.claude/implement`).

## setup

1. **Config.** Read `.claude/harness.config.json` (schema: `reference/config.md`). Missing →
   ask for each field in one round and confirm the file before writing it. Never guess
   ports or check commands: read them from the repo (its dev docs, compose files, app
   configuration, `repo-context.md` if `/implement` has written one). Nothing about one
   computer goes in it.
2. **Does the app read them?** For each `ports` entry and `env` key, find where the app or
   its tooling reads it (an environment variable, a config file that falls back to one). A
   port or name that is hard-coded cannot be separated per lane: list each one with the file
   and line and propose the smallest change that reads it from the environment (with the
   current value as the default). Don't make that change here; it is ordinary work for
   `/implement`. Until it is made, the setting that cannot move is not isolated: say so.
3. **This machine** (`reference/machine.md`). `python <skill>/scripts/machine.py show` says what
   is in force, from where, and how many processors there are. No file yet → when the project
   still has values committed, offer `machine.py adopt`; otherwise ask in one round for lanes
   (propose 1 until a lane has run cleanly), the CPU and memory budget, the spending limits and
   any fixed worktrees, and write them with `machine.py set`. Never commit these.
   `set` and `adopt` also write the scripts' settings; with nothing to change, run
   `machine.py derive`. Scripts refuse stale settings, so derive again after every config change.
4. **Check:** `REPO=… bash <skill>/scripts/slot.sh list` and `budget.sh status` run cleanly.
   Report the slots, the port block each gets, and anything not isolated.

## status

`slot.sh list` and `budget.sh status`, shown as two short tables. Stale slots (worktree
gone) are reclaimed by the next `acquire`; say so rather than deleting them.

## run

`REPO=… bash <skill>/scripts/budget.sh <job> -- <command>`: wait for room, run, free it, with
the command's exit code. Long jobs go in the background (`run_in_background`); they may
wait. Inside a lane's worktree, load its slot first: `set -a; . ./.env.lane; set +a; …`.

## ci — the daily scheduled run

1. Read `ci` from the config (cron, setup steps, commands). Missing → ask.
2. Render `<skill>/templates/daily-ci.yml` into `.github/workflows/ai-sdlc-daily.yml`:
   replace `__CRON__`, `__SETUP__` (the setup steps as YAML, indented to the steps list) and
   `__COMMANDS__` (one command per line, indented under `run: |`). Show the file and write
   it only on the user's confirmation. It is a repo change: it is committed with other work,
   never by this skill.
3. Say what it does: runs every check once a day on the default branch (and on demand from
   the Actions tab); on failure it opens or updates one issue labelled `daily-ci-failure`
   listing the commits merged since the last green run; on success it closes that issue.
   `/deliver` pauses auto-merge while that issue is open.

## How other skills use it

- `/implement` (any mode, when the repo has the config): a worktree build acquires a slot
  (`slot.sh acquire <worktree> <branch>`), writes its env (`slot.sh env <k> <worktree>`) and
  runs heavy checks through `budget.sh`; the slot is released when the worktree is removed or
  the lane parks (`build.md` step 2, `lane.md`).
- `/deliver`: dispatches no more lanes than free slots, up to the machine's `lanes`.

## Rules

- Never kill another lane's process or delete a held slot whose worktree exists.
- Don't weaken a job's weight to make it start sooner, or raise the machine's lanes, budget or
  spending; change them with the user.
- Nothing here changes the repo except `.claude/harness.config.json` and the workflow file,
  both only on confirmation, and `.env.lane` in lane worktrees (kept out of git through
  `info/exclude`).
