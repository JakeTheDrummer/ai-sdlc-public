# Lane mode — `/implement <n> --lane [--slot <k>] [--goal <id>]`

A lane is one ticket built without anyone at the keyboard, in its own session and worktree,
usually started by `/deliver`. It runs the **same flow** as interactive `/implement` (Step 0,
tiers, planner, implementer, standards, review, checks, screenshots, docs, PR) and changes
only **who approves**: rules in `.claude/product/autonomy.yaml` (shape: the `deliver`
skill's `reference/autonomy.md`) and two agents replace the gates. Anything only the owner
can settle **parks** the lane: it records the question, frees its slot and ends the session.
**An owner decision is never defaulted, guessed or timed out.**

No `AskUserQuestion`, no form, no plan mode, no "shall I…?" in lane mode: a lane may run
headless, and a dialog left open stops `/deliver` hearing that the lane parked. The owner
answers lane questions by clicking in the director's session or in Bridge, both drawn from
the lane's question records (`reference/questions.md`, "The record").

**The owner typing here changes none of this.** Answer what they ask, record a decision they
give as their answer (`questions.py answer <record> "<their words>" --source lane`, then as
`/deliver answer` does), act on what they tell you to do, and carry on under the gates table. A
lane that has been spoken to is still a lane: it does not start offering choices the table
says it makes itself (which review findings to fix, how to split a commit, whether to go on).

## Start

1. **Step 0** as usual (config, guard, run context). Without `.claude/product/autonomy.yaml`,
   stop: lane mode needs the owner's written decision rights. Write `Goal:` (the `--goal`
   label only) and `Lane:` (the slot number alone, e.g. `Lane: 2`) into `run.md`'s State, keeping a `Goal uid:` line the
   director wrote. Pass the goal label to the plan start: `ROLE=lane run.sh begin <n> <slice>
   plan --goal <label> --budget <per_slice_usd>` (`run.json`'s `goal`, `mode` and session).
2. **Parked?** If `run.md` shows `Parked on: <id>`, look for the owner's answer to each open
   id in `run.md`'s *Product decisions* (written there by `/deliver answer`). Any still
   unanswered → report `PARKED: still waiting on <ids>` and end. All answered →
   `ROLE=lane run.sh unpark <n> <slice>` and continue from the recorded stage; where an
   answer names a design (`see <path>`), first `git fetch` and merge `origin/<default>` into
   the branch, so the drawing is there to build from. A
   `merge_approval` is answered only by an answer that begins `changes:`: continue with
   "Changes requested on a high-risk merge" (below). Until then the owner may still merge
   the PR, so report `PARKED: waiting for the owner's merge of #<pr>` and end. (A park named
   `pivot-…` or `stop-…` was set by `/deliver`, which lifts it before re-dispatching; if it is
   still set, report `PARKED: held by /deliver` and end.)
3. **Worktree and slot.** Always build in a worktree (`build.md` step 2: the existing one, or
   create one). With `.claude/harness.config.json`, acquire the slot (`--slot <k>` if it is
   free, else any) and write its env. No free slot → report `FAILED: no free slot` and end.
4. **Mark and emit** as in interactive runs (`reference/metrics.md`), with `ROLE=lane` for
   `park`, `unpark` and `decision`.
5. **Ticket page** (`ticket_page: on`): the bundled steps re-make its file; a lane with no
   artifacts tools publishes nothing and the director publishes it. With the tools (a
   `/deliver next --lane` session) it publishes as `reference/ticket-page.md` says.

## Gates

| Interactive gate | In a lane |
| --- | --- |
| Session cost notes (SKILL.md Step 0.5) | skip |
| Tier | the same rules; Complex is allowed, and the gatekeeper approves its plan alone only where `auto_approve_plan_when.tier` lists `complex` |
| Questions for the user (planner `QUESTIONS`, the brief's **Product decisions**, Inline questions) | only what "Who decides" (`deliver` skill, `reference/autonomy.md`) leaves to the owner; each becomes an **owner decision**: park (below) |
| The brief's **Decided for you** | not asked; copied into the PR (below) |
| A diff over `auto_merge.max_changed_lines` | build on and open one PR (the risk check sends it to the owner, or `over_size: second_review` to the second review); split only where the brief already says how |
| Clean-code verdict (`auto_merge.code_quality: required`) | "Code quality", below: one fix round, then park with what is left |
| Plan mode and approval | spawn `implement-gatekeeper` (see "Gatekeeper"). `APPROVE` → record "approved by gatekeeper" in `run.md` and go on to build. `ESCALATE` → park with its items |
| Board move, branch | as `build.md`, without asking |
| VS Code | never asked: open `code <worktree>` only when `implement.config.json`'s `open_editor` is `true` (or the older `"lane": {"open_editor": true}`); `"ask"` counts as off |
| Implementer `BLOCKED`, plan wrong | planner `revise-section`; then the gatekeeper again on the revised brief |
| Implementer `BLOCKED`, only the owner knows | park |
| Design check `REPLAN` | park: "approve the revised sections of brief.md?" (a `plan_approval` record: the owner sees the revised plan on the ticket page first, `reference/ticket-page.md`, "The plan for approval") |
| Standards finding needing `approval` | park (architect) |
| Plausible review findings and simplifications | the lane fixes them when the fix stays inside the brief's files (each recorded as an agent decision); anything else is a **follow-up**, handled exactly as `autonomy.yaml`'s `follow_ups` says (`list_in_pr` by default; `ticket` raises issues with `follow_up_label` and emits `ticket kind=agent-raised`; `ask` puts one question to the owner at the PR). Never raise a ticket the owner's file doesn't allow |
| Hand check needs a person (sign-in, a device) | park |
| Model escalation (`agents.md` §5) | once, on `opus`, if the slice is under `per_slice_usd` (Budget, below); a second failure parks |
| Screenshot difference `design` or `unsure` | park; `fix` → fix it as usual |
| A question only a drawing can settle (layout, a new screen or state, a design behind the app) | park, saying `needs drawing: <what>` in the question's context, so `/deliver` offers a design session; never draw or edit the design in the lane |
| An existing test fails at random and blocks the check set | `unreliable_tests: fix_within_limits` → "Repairing an unreliable test", below; else park |
| Commit, push, PR (`pr.md` step 1) | no question: commit, push, open a **draft** PR (below) |
| Merge | `implement-risk` decides whether it may merge without the owner (below) |
| Next slice | end the session; `/deliver` dispatches the next |

**Budget.** At each stage start, `run.sh begin <n> <slice> <stage> --budget <per_slice_usd>`
(this machine's: `python <harness>/scripts/machine.py get spend.per_slice_usd`, read once at the start): it marks the stage, emits it, runs `usage collect` for
the slice and prints `budget: $<cost> of $<usd> ok|over`. `over` → park with class `budget`
("continue past $<budget>?").

## Fewer calls

A lane's coordinator re-reads its whole context on every call, so each call it saves is
worth that context. Nothing is dropped: every step, check and record stays as written.

- **Bundled steps.** Use the `run.sh` steps that do a fixed sequence in one call
  (`reference/metrics.md`, "Bundled steps"): `begin` at a stage start, `checks` for the full
  check set (`build.md` step 11), `pr-opened` after the draft PR, `merged` after a merge.
- **Batch the rest.** Commands that don't depend on each other's output go in one Bash call
  (`git add`, `git commit` and `git push`; an `emit` with the step it reports).
- **Overlap independent waits.** Start subagents that don't need each other's result in the
  same message: every review of the build ("Reviews first, then the checks once", below), and
  the screenshot capture with the full check set (`build.md` step 11).
- **Don't poll a subagent.** When one is still running, end the turn with no other call; its
  result wakes the lane. Every turn the lane ends also sends `/deliver` a note, so a lane
  ends a turn only to wait, never to report progress.
- **Read little.** `run.md`'s State, a log's last lines, `git diff --stat`: never a full
  diff, a whole check log or a transcript in the coordinator.

## Parking — how a lane waits for the owner

Park once, with everything: collect all the items open at this stage before parking, so the
owner is not asked again by the next resume. For each item the owner must settle:

1. Number it `D-<n>-<k>` (next free k in the run) and write its **record**,
   `<run dir>/questions/D-<n>-<k>.json` (`reference/questions.md`, "The record"): context,
   2–4 options each with pros and cons, the recommended one first, what reversing costs,
   and **holds** — what cannot proceed until it is answered. `<class>` from
   `autonomy.yaml` (`ask_product_owner` or `ask_architect` lists), or `plan_approval`,
   `merge_approval` (with `pr`), `budget`. A `plan_approval` asks about the plan in
   `brief.md`: the owner approves it from the ticket page, which the director publishes
   (`reference/ticket-page.md`, "The plan for approval"), so its context says what to look
   at there, never "see brief.md".
2. `ROLE=lane run.sh decision <n> <slice> D-<n>-<k> <class> owner asked "<5-word summary>"`.
   It checks the record and refuses a missing or invalid one: fix what it lists.
3. Where the round's page is due (`reference/questions.md`, "The explainer page", "When":
   the repo's `explainer`, so with `always` every round), fill `explain` on the records that
   need more than four lines and make the page file for the whole round, after all its records
   are written
   (`explain.py page <records> --out <run dir>/questions/page-<k>.html`); the director
   publishes and links it. Don't publish it yourself.
4. Once all items are recorded, in one Bash call: `questions.py sync-run <run dir>` (writes
   `run.md`'s `## Waiting on the owner` from the records) and, for each record,
   `questions.py render <record> --as github > <tmp>` then `gh issue comment <n> -F <tmp>`,
   so the owner can also answer from GitHub. `/deliver` reads replies to it.

Then `ROLE=lane run.sh park <n> <slice> <first id>`, release the slot
(`slot.sh release <worktree>`; the worktree and branch stay), log it in `run.md`, and end with
the lane report. The owner's answers reach `run.md`'s *Product decisions* through `/deliver
answer` (recorded there as `owner answered`), or, for one that needed drawing, through the
owner's design session (the `ui-design` skill), recorded the same way; resuming is
`/implement <n> --lane` again.

## Gatekeeper

Spawn `implement-gatekeeper` (or `ai-sdlc:implement-gatekeeper`) with:
```
Run directory: <run dir>        Repo: <repo path> (<config.repo>)
Autonomy: <repo path>/.claude/product/autonomy.yaml
Running lanes: <run dirs of the other lanes in <root>/deliver/state.md, or "none">
Task: gate brief.md
```
It returns `APPROVE — <reason>` or `ESCALATE` with items, each already a question with its
class. Emit `gatekeeper verdict=<v>`. Product decisions it lists go through parking; it is
never asked to answer them.

## The base branch

`<base>` below is the branch this PR targets: `config.default_branch`, or the epic branch
where the repo's rules send a child's PR there. The agents that read a diff get that branch,
so they judge this change and not the whole epic. A child branch takes `origin/<default>` in
through its epic branch. Before the gatekeeper reads `autonomy.yaml`, check that the worktree's
copy matches `origin/<default>`'s (`git diff --quiet origin/<default> -- .claude/product`); if
not, merge it in first: an old epic branch can carry old rules.

## Repairing an unreliable test (`unreliable_tests: fix_within_limits`)

The limits are in the `deliver` skill's `reference/autonomy.md`, "Unreliable existing tests".

1. **Prove it.** Run the same test on a clean copy of `origin/<base>`, repeated until it fails
   there (through `budget.sh` with a harness; at most 30 repeats). It never fails there → treat
   it as caused by this ticket.
2. **Write it down** in `brief.md`: `## Addendum — Test repair (D-<n>-<k>)` with the test and
   file, the failure, the clean-copy run (commit, repeats, failures, the failing line), the
   cause, and the repair.
3. **Repair it** (`SendMessage` the implementer), then spawn the gatekeeper as in "Gatekeeper"
   with `Task: gate test repair D-<n>-<k>` and the repair's diff. `APPROVE` → log `Gatekeeper
   APPROVE test repair D-<n>-<k>` in `run.md`, record `run.sh decision … implementation_within_brief
   agent taken "reported: <summary>"`, add it to "Decided for you", and go on with the checks.
   `ESCALATE`, or outside the limits from the start → park with its question.
4. The second review always runs for this PR, whatever its size and paths.

A repair the second review questions goes to the owner; don't rework it to get it through.

## Reviews first, then the checks once

Every check that runs again after a late finding is time nobody gets back, so in a lane all
the reviews read the build **before** the full check set, and side by side. This replaces the
order of `build.md` steps 8, 9 and 11; what each review looks for does not change.

1. The implementer is `DONE` (its own targeted checks pass) and the docs are written →
   commit the build on its branch. Nothing is pushed yet.
2. In **one message**, spawn every review this change needs, each with `Base: origin/<base>`
   so that it reads the commits: the standards check (`build.md` step 8), the code review
   (step 9), the code-quality verdict and the second review (below, where they apply).
3. When all have answered, sort their findings once: take the ones that hold, drop doubles,
   and settle the rest as the gates table says. Anything only the owner can settle → park with
   all of it together.
4. **One fix round** with everything, the implementer's targeted checks on what it touched,
   commit. Then ask again only where the rules below say so: a fresh second review or quality
   verdict where its findings led to code changes. Words only → nobody is asked again.
5. Bring `origin/<base>` into the branch (`git merge`, never a rebase of a pushed branch), so
   that the checks run on what will be merged. Then the full check set, **once** (`build.md`
   step 11), with the screenshots alongside.
6. Push, open the PR and go on ("Draft PR and merge").

**What runs again, and when.** After the full set, only what a later change can affect:
- *a check failed:* the fix's checks (`build.md` step 11). If the fix changed code, the quality
  verdict and the second review are asked again for it, as for any code they have not read;
- *words only* (documents, comments): the checks a documentation change needs;
- *`<base>` moved before the merge:* merge it in, look at what came with it (`git diff --stat`
  of the merge) and run the checks for the areas **both** sides touch or that one builds on,
  by the repo's own table of checks where it has one. Nothing in common → the build and the
  checks that read the whole repository (formatting, contracts, numbered documents, decision
  pages). A clash,
  a migration on both sides or any doubt → the full set.

## Code quality (`auto_merge.code_quality: required`)

With the other reviews (above), spawn `implement-quality` (or `ai-sdlc:implement-quality`):
```
Repo: <worktree>    Run directory: <run dir>    Base: origin/<base>
Generated: <auto_merge.generated>
```
Save its reply as `<run dir>/quality.md` and emit `quality verdict=<CLEAN|PROBLEMS> count=<k>
round=<r>`. `PROBLEMS` → `SendMessage` the implementer once with all of them, re-run the
affected checks, commit, then ask a **fresh** `implement-quality`. Still there, or a fix that
would change the design or leave the brief's files → one owner decision each, class
`code_quality`: the question names the file and the problem, `explain.visuals` holds the
excerpt (`kind: code`, only the lines that matter), and the options are the suggested fix,
accepting it as it is, and any other real way on. Park with them. An accepted one is in
`run.md`, so it is not raised again.

The verdict counts for the commit it names: code changed after it (a later fix) → ask again
before the risk check.

## Second review (`second_review`)

With the other reviews (above), when the change touches what the checklist's line 3 lists (`high_risk_paths` included) and `high_risk_review: second_review`, or is over
`max_changed_lines` and `over_size: second_review`, or when it carries a test repair (a repair made
later, for a check that failed, is reviewed then). Not when a file matches `owner_paths`: the
owner merges that one anyway. Spawn `implement-second-review` (or
`ai-sdlc:implement-second-review`):
```
Repo: <worktree>    Run directory: <run dir>    Brief: <the slice's brief>    Base: origin/<base>
```
Say nothing about the first review's findings. Save its reply as `<run dir>/second-review.md`
and emit `second_review verdict=<PASS|FINDINGS> count=<k> round=<r>` (`PASS WITH DOC FIXES` is a `PASS` with
its count). A `fix` finding you agree
with → the implementer fixes it, the affected checks run again, commit, push, and ask a
**fresh** one: **at most four rounds** for a PR, each round's findings all agreed with and fixed
before the next. A finding you dispute, an `owner` one (in any round), or any finding in the
fourth round → the risk check returns `HIGH`, and the `merge_approval` question quotes the
finding and, if you dispute it, why. Agree with a finding because it is right, never to reach
another round.

**`PASS WITH DOC FIXES`** (only words in documents or comments were wrong) needs no further
round: correct them, run the checks a documentation change needs, commit, push and go on to the
risk check, which confirms that nothing but words changed since the reviewed head. Change
anything else in that commit and the pass is gone: ask a fresh one. `implement-quality` is not
asked again for it either. In a mixed `FINDINGS` reply, correct the `doc` ones with the rest.

## Draft PR and merge

1. Check numbers, commit and push as `pr.md` steps 2–4. Open the PR as `pr.md` step 6 with `--draft`, and
   add to its body, before *Verification*:
   ```md
   ## Decisions taken
   - D-<n>-<k> (<class>, agent) — <summary>
   - D-<n>-<k> (<class>, owner, answered <date>) — <answer>
   ```
   from `<root>/decisions.csv` for this slice (`taken` and `answered`; none → "None"), and
   ```md
   ## Follow-ups
   - <file or area> — <finding> — <suggested next step> (<issue link when follow_ups: ticket>)
   ```
   (none → "None"), and
   ```md
   ## Decided for you
   - <choice> — <principle id, or class> — instead of: <other option> — to change: <what it touches>
   ```
   from the brief, plus any such choice made while building (none → leave the section out).
   Screenshots (`pr.md` step 7): post them when the repository is private, or when
   `implement.config.json` has `"lane": {"post_screenshots": true}`; otherwise note in the PR
   that they are in the run directory.
   Then `ROLE=lane run.sh pr-opened <n> <slice> <pr> --draft` (the `stage` and `pr`
   events, the `pr` mark, `Stage: pr`, the Log line and `usage collect`, in one call).
2. With the full local check set green (`build.md` step 11), `gh pr ready <pr>`; emit
   `pr number=<pr> draft=false` and run `ROLE=lane run.sh set <n> <slice> pr.draft false`
   (`run.json`) in the same Bash call.
3. Check that the quality verdict and the second review, where they apply, name the code being
   merged ("Reviews first", above). Then spawn `implement-risk` (or `ai-sdlc:implement-risk`):
   ```
   Run directory: <run dir>        Repo: <repo path> (<config.repo>)    PR: #<pr>
   Autonomy: <repo path>/.claude/product/autonomy.yaml    Base: origin/<base>
   Task: risk
   ```
   Emit `risk verdict=<v> failed=<lines>`.
4. **`LOW`** and `auto_merge.enabled` → bring the branch up to date (it must contain the
   current `<base>`; if not, `git merge origin/<base>` into it, never a rebase of a
   pushed branch, push, re-run what "What runs again" says, and ask `implement-risk` again); with
   `config.docs.numbered`, run `doc_numbers.py check` and on a clash renumber this branch's
   entries, commit, push and re-run the affected checks (`reference/docs.md`, "Numbered
   entries"), and with `config.docs.decisions` run `decision_pages.py check` and fix what it
   names the same way; then merge with the repo's merge method (`pr.md`, "Merge method"):
   `gh pr merge <pr> --<merge|squash|rebase> --delete-branch`, then, in the same Bash call,
   `ROLE=lane run.sh merged <n> <slice> <pr> auto` (emits `merge route=auto pr=<pr>` and
   `stage stage=merged`, sets `Stage: merged`, logs it, and runs `usage collect … --pr <pr>`);
   release the slot, and remove the
   worktree unless it is the slot's fixed worktree (`slot.sh worktree <k>`), which is detached
   on `origin/<default>` and kept.
   **`HIGH`, and the only failed line is 4 because of a file outside the brief** → first see
   whether the PR can do without it. It can when the ticket's criteria and the check set still
   pass with that file back as it is on `<base>`: take it out, commit, push, say so in a PR
   comment, list it under **Follow-ups**, and run the checks it affects, the quality verdict,
   the second review (where it applies) and the risk check again on the new head. Once only.
   Never do it to a file the work needs, to hide a change, or by moving the same change into a
   file the brief lists: those go to the owner, as does a second `HIGH`.
   **Any other `HIGH`** → comment on the PR with the failed lines, then park with class
   `merge_approval` ("merge #<pr>?"). Its question in `run.md` gives the owner two ways on:
   **merge** it themselves (`gh pr merge <pr> --<method> --delete-branch`), or **send it
   back** with an answer that begins `changes:` (`/deliver answer D-<n>-<k> changes: <what to
   change>`, or the same words as a reply on the issue). A merge: `/deliver` notices it and
   closes the lane. A `changes:` answer: the lane resumes (below).

## Changes requested on a high-risk merge

The owner's answer to the open `merge_approval` reads `changes: <note>`. The note is the
owner's answer, not a new question: never ask it back, and never merge before the risk
check has run again.

1. **Record it** (Start step 2 has unparked the run). Append to `brief.md` a section
   `## Addendum — changes requested (D-<n>-<k>, <date>)` with the note word for word, and
   log `Changes requested on #<pr> (D-<n>-<k>): <note>` in `run.md`.
2. **Same branch, same PR.** Work in the lane's existing worktree on the PR's branch (never
   a new branch or PR). `gh pr ready <pr> --undo` puts it back to draft while it changes.
   `run.sh mark <n> <slice> build`.
3. **Build the addendum.** Spawn a fresh implementer (`agents.md` §2) with
   `Task: feedback — address the addendum D-<n>-<k> in brief.md`. The gates table holds as
   in any build: a note that changes the plan → planner `revise-section`, then the
   gatekeeper; a note only the owner can settle (it is ambiguous, or it conflicts with an
   answered decision) → park with a new id, quoting the note.
4. **Check it again, in full.** Standards, review, the **full** local check set and
   screenshots for changed UI (`build.md` steps 8–12), not only the checks the change
   touches. Commit and push to the same branch (no force-push). Refresh the PR body's
   *Decisions taken* (the owner's answer is now in `decisions.csv`) and *Follow-ups*.
5. **Tell the PR.** `gh pr comment <pr>` headed `Changes requested (D-<n>-<k>) — addressed`:
   one line per change made for the note, and the checks' result. Then `gh pr ready <pr>`.
6. **Ask the risk agent again** (merge step 3) and go on from merge step 4 with its new
   verdict: `LOW` takes the normal auto-merge path; `HIGH` comments and parks again with a
   **new** `merge_approval` decision (the next free id), whose context says which changes
   were requested and what was done.

## Long sessions

A lane runs its slice to the end in **one session**, using the model's whole context window:
it never ends or hands over because of its size. Near the window's edge Claude Code compacts the conversation
on its own, so at every stage boundary make sure `run.md`'s State and Log are current
(`begin` and the bundled steps do this): after a compaction, carry on from `run.md` and
`brief.md`, not from what the summary remembers.

## Model

The coordinator runs on the model `/deliver` chose (`deliver` skill, `reference/dispatch.md`,
"The lane's model"). That never changes the subagents: the planner runs on Opus and the
implementer, gatekeeper, quality and risk agents on Sonnet and the second review on Opus,
from their definitions, and model
escalation (`agents.md` §5) is as written.

## Lane report (the session's last message)

```
LANE #<n> <slice>: DONE | PARKED | FAILED
PR: #<pr> (<draft|ready|merged by auto-merge|waiting for the owner's merge>)
Waiting on the owner: <ids — or none> (answer in the `/deliver` session, in Bridge or on the issue)
Decisions taken: <count> (agent) · Checks: <first-pass|fixed|failing> · Cost so far: $<est>
Ticket page: <run.md's Ticket page link, or "the director publishes it"> (only with ticket_page on)
Next: <what resumes it, or "nothing">
```

When parked, follow the report with the questions exactly as `questions.py render <records>
--as md` prints them: never a summary or a rewording of your own (no "The problem" / "Your
options" prose). Also append the report to `run.md`'s Log. `/deliver` reads `run.md`, the
records and the events, not this chat.

Before a `PARKED` or `FAILED` report, record the outcome for `run.json`:
`ROLE=lane run.sh lane-end <n> <slice> parked|failed`. A DONE lane has already run `merged`.

## Never, in a lane

- Answer, default or assume an owner decision, or treat silence as consent.
- Edit the goals (`<root>/goals/`) or `autonomy.yaml`.
- Look for another way round when this session's permissions refuse a merge: park with class
  `merge_approval`, saying what was refused.
- Merge a PR the risk agent rated `HIGH` (an answered `changes:` is not approval: it sends
  the PR back through the checks and the risk agent), force-push, push to the default
  branch, or merge while an issue labelled `daily-ci-failure` is open (the risk agent checks).
- Use another slot's ports, database or names, or stop a process this lane didn't start.
