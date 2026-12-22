# Sub-command: build — move to "doing", branch, implement, review

**Goal:** from an approved brief, move the board item, cut the branch, have the change
built and verified, keep docs current, review it. If `run.md` shows no approved brief, run
`plan` first; the implementer never starts from the bare issue.

**No extra confirmation to start.** The go-ahead is either the plan approval (full flow;
the plan named the board move and branch) or the user invoking `/implement build`. Steps 1
and 2 then run without asking, unless something differs from what was approved (see each
step). Apart from the questions a step names, the next stop for the user is the gate at
step 13.

## Steps

1. **Board → "doing"**, if the board has a work-in-progress Status (discover the name;
   ask only if it is ambiguous):
   ```sh
   export OWNER=<config.owner> PROJECT_NUMBER=<config.project_number> REPO=<config.repo> CACHE=<root>/board.tsv
   item=$(bash <skill>/scripts/gh-project.sh item-for-issue <n>)
   bash <skill>/scripts/gh-project.sh set "$item" Status "<doing column>"
   ```
   Record the item id in `run.md`.

2. **Branch** from an up-to-date default branch. The prefix comes from `run.json`'s
   `issue.type` (`<root>/<n>/run.json`; feature → `feat`, bug → `fix`, chore → `chore`). When
   it is null: the title's `<type>:` prefix on older issues; otherwise ask (interactive) or
   use `feat` and record it as an agent decision (lane).
   ```sh
   git fetch origin
   git switch -c <type>/<config.branch_key>-<n> --no-track origin/<config.default_branch>
   ```
   Dirty tree or a different base wanted → ask. Record the branch in `run.md`. Order: the
   branch or worktree, then the slot (when there is a harness), then, from the worktree (or
   the new branch),
   `REPO=<config.repo> bash <skill>/scripts/run.sh begin <n> <slice> build [--slot <k>]`
   (the mark, the `stage` event, `Stage: build` and `run.json`'s branch, worktree and slot in
   one call; a lane adds `--budget <per_slice_usd>`: `lane.md`, "Budget").

   **Worktrees.** Never switch branches in the main checkout when the user asked for a
   worktree or other sessions share it: `git worktree add --no-track -b
   <type>/<config.branch_key>-<n> <repo>/.claude/worktrees/<config.branch_key>-<n>[-<slice>]
   origin/<config.default_branch>` (or the repo's existing worktree folder), and use the
   **worktree path** as the repo path from then on. **Already in a worktree** (this
   session's repo path is one, per `git worktree list`): don't create another; cut the
   branch in place (`git switch -c … --no-track origin/<default>`; renaming the app's own
   branch is fine). Either way record the path and branch in `run.md`, run the repo's restore
   step from `repo-context.md` (a fresh worktree has no dependencies). Open Visual Studio Code
   on it only as `config.open_editor` says (off by default, no question): `true` → `code
   "<worktree path>"` (which also focuses a window already there); `"ask"` → ask once, then
   the same on yes.

   **Slot** (only with `.claude/harness.config.json`; the sibling `harness` skill): in any
   worktree, `REPO=<config.repo> bash <harness>/scripts/slot.sh acquire <worktree> <branch>`
   then `slot.sh env <k> <worktree>`; record `Slot: <k>` in `run.md`'s Notes for agents.
   Every later command that starts the app or runs tests loads `./.env.lane` first
   (`set -a; . ./.env.lane; set +a`), and every check in the config's `jobs` runs through
   `bash <harness>/scripts/budget.sh <job> -- <command>`. Release the slot (`slot.sh release
   <worktree>`) when the worktree is removed. No free slot → ask (interactive) or park
   (`lane.md`).

3. **Docs that tests read** — make those edits first (`reference/docs.md`).

4. **Implement.** Spawn the implementer (`agents.md` §2, §4) and record its name in
   `run.md`. Inline: build it yourself under the same rules, and write a short
   `report.md` too.

5. **Check the report** (`agents.md` §5): the reply's STATUS and failing-check lines, then
   `git diff --stat` (never the full diff in this session). The implementer ran only the
   checks for what it changed: don't run them again here, and don't run the full set yet
   (step 11). Tell the user the result in a line; log it in `run.md`. Don't commit.

6. **Design check — by exception** (`agents.md` §6).

7. **Docs** — `reference/docs.md`. Small edits inline, or `SendMessage` the implementer.

8. **Standards check, before code review** (a lane runs steps 8 and 9 side by side with its
   other reviews: `lane.md`, "Reviews first, then the checks once") — only when the repo path has
   `.claude/standards.config.json`; otherwise skip silently. Run it in a Sonnet subagent
   (`agents.md` §7).
   - Every `new` finding, check failures the change caused included, is fixed **before**
     the review: `SendMessage` the implementer once with them (Inline: fix them yourself),
     then re-run the checks for what that touched. Don't start a second reading round.
   - A finding that needs approval (an exemption, a folder or word the rules don't list)
     or a decision → ask the user. Never add an exemption yourself.
   - `existing` findings → note them for the user; don't widen the change.
   - Log the result in `run.md`. **The review does not start while a check the change
     broke still fails or a `new` finding is unanswered.**

9. **Code review, then one fix round.** Review in a Sonnet subagent (`agents.md` §7) at the
   effort the user last chose (`medium` if none), so the diff stays out of this session.
   Ask about the plausible-only findings and simplifications in **one** question (or say why
   none applies). Then `SendMessage` the same implementer **once** with everything: the
   confirmed bugs, the findings the user chose and anything else the user has asked for
   meanwhile. A change the user asks for while the implementer is working waits for this
   round, unless it changes what is being built at that moment. Re-check as in step 5,
   and where step 8 applies, run its configured checks (not its reading pass) on what the
   fixes touched. Out-of-scope findings → note them for the user; don't widen the change.

10. **Hand check** — only when the repo or the user asks for one and a person could see the
   change. **One**, after the fix round, in a subagent, short and time-limited
   (`agents.md` §7). A fault it finds → tell the user, who decides whether to fix it now or
   note it. What it did not check goes in the PR text.

11. **Full check set, once, on the final code.** Run the brief's full verification yourself
    (the repo's list), one heavy job at a time (with a harness config: each through
    `budget.sh`, which lets other lanes' jobs share the machine), with slow end-to-end tests last where the
    repo's rules call for them. **One call:** write the list once to `<run dir>/checks.tsv`,
    one line per check, `<name><TAB><harness job, or -><TAB><command>`, in the order to run,
    then
    ```sh
    REPO=<config.repo> bash <skill>/scripts/run.sh checks <n> <slice> <run dir>/checks.tsv [--warn RE] [--error RE]
    ```
    It runs each check (loading `./.env.lane` when present, through `budget.sh` when a job is
    named), **keeps each check's output** in `<run dir>/checks/<check>.log`, scans it for
    warnings and runtime errors (`run.sh scan`; pass the repo's `metrics.warning_patterns` /
    `runtime_error_patterns` as `--warn` / `--error`), emits the `checks` event and logs the
    result in `run.md`. It prints one line per check and, for a failure, only that log's last
    lines, so the full output stays out of this session; read more of a log only if those lines
    don't show the cause. Prove any ASSUMED pre-existing failure (`agents.md` §5). A
    failure caused by the change → `SendMessage` the implementer the failing lines, then
    re-run that check and whatever the fix can affect (`--only <a,b>`), not the whole set
    unless the fix is broad. Bring a base branch that has moved in **before** this step, so it is
    in the one full run; when it moves again later, run the checks for the areas both sides touch.
    When you prove a check on a clean default branch (`agents.md` §5), record its
    warnings there with `run.sh baseline <check> <log>`.

    **Screenshots alongside.** Where step 12 applies, spawn its capture subagent in the same
    message as the `checks` call, so the two waits overlap; both use the final code. A fix
    the checks lead to that touches a captured area → capture those areas again, as step
    12 says for its own fixes.

12. **Screenshots, of the final code** — only when the repo path has
    `.claude/screenshots.config.json` and a person could see the change; otherwise skip
    silently, or say in a line why nothing shows. Run the `screenshots` skill's `capture`
    in a Sonnet subagent (`agents.md` §7), so the pictures stay out of this session.
    **Only the areas the change touches**, each compared with its design where there is one.
    - A difference to `fix` → `SendMessage` the implementer (Inline: fix it yourself),
      re-run the checks for what that touched, and capture those areas again.
    - A difference needing a decision, or a design that is behind → ask or tell the user;
      never change a design to match without the repo's rules allowing it.
    - A capture that cannot run → say so at the gate and in the PR; don't replace it with
      hand-taken pictures. Log the result and the pictures' folder in `run.md`, and emit
      `screenshots dir=<pictures folder> diffs=<k> fix=<k>` so the slice keeps its pictures
      for the dashboard and the development log.

13. **Gate.** Summarise: tier and models, diff at a high level, deviations, design-check
    rounds, docs touched, check results (the standards check included, with what it did not
    judge), what the hand check did and did not cover, and where the screenshots are with
    their differences from the design, so the user can look before anything is raised. Set
    the stage in `run.md`, then hand off to `pr` (which asks about committing).

## Metrics (`reference/metrics.md`)

| Step | Emit / record |
| --- | --- |
| 2 | `emit <n> <slice> orchestrator stage stage=build` (done by `run.sh begin`) |
| 5 | `emit … build status=DONE\|BLOCKED`; on BLOCKED also `emit … block reason=plan\|owner` |
| 6 | `emit … design_check verdict=<v> round=<k>` |
| 8 | `emit … standards new=<k> existing=<k> approval=<k>` |
| 9 | `emit … review confirmed=<k> plausible=<k>`, then `emit … review_round round=1` when fixes go out |
| 11 | `emit … checks first_pass=true\|false failed=<k>` on the first full run, and again after a fix (done by `run.sh checks`) |
| 12 | `emit … screenshots diffs=<k> fix=<k>` |
| escalation (`agents.md` §5) | `emit … escalation model=<model>` |
| a ticket raised for something out of scope (lane mode with `follow_ups: ticket`, or the user asked) | `emit … ticket issue=<k> kind=agent-raised` |
