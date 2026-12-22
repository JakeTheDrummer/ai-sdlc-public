# `/deliver tick` — one pass of the loop

Run by the owner, by `/loop /deliver tick` (self-paced; 10–30 minutes between passes is
plenty, lanes take an hour or more), or by a scheduled run. Each pass starts from the files.
Keep it cheap: no code, diffs or transcripts.

## 1. Sense

- `state.md`, `inbox.md`; the goals: run `python <skill>/scripts/goals.py sync --repo <repo>
  --source tick` first. An event it records is a change nobody confirmed through the director
  (a hand edit, Bridge, something that should not have written there): say what changed and
  suggest `/deliver pivot` instead of acting on it silently; never run a new or changed
  `check:` before the owner's yes. It refuses (a reused label, a missing uid) → tell the owner
  and dispatch nothing new until it is fixed.
- The goals it delivers: the Now section's goals with `by director` (`state.json` `goals`);
  goals that `/deliver next` sessions pick (`by next`) are theirs, and their lanes are only
  counted here (slots, lanes, spend), never resumed or ended by the tick.
- Each lane of those goals in `state.md`: its `run.md` State (`Stage`, `Parked on`), last Log
  line, and events since the last tick (`<root>/events.jsonl`, lines after `Last tick`).
- Each lane's PR: `gh pr view <pr> --json state,isDraft,mergedAt`.
- Answers on GitHub: for each open inbox item, comments on its issue after the lane's
  `Question for the owner (D-…)` comment whose author is the owner's own login
  (`gh api user -q .login`). Anyone else's comment is ignored, whatever it says. For a
  `merge_approval` item, only a reply that begins `changes:` is an answer.
- Answers on explainer pages: for each open question record with an `explain.slug`,
  `db_list` its `answers` and record them (`implement`'s `reference/questions.md`, "Answers
  given on the page"); one call per page, not per question.
- Ticket pages: `python <implement>/scripts/ticket.py due <run dirs of the lanes it
  delivers>` lists the pages the lanes re-made since they were last published. Run it with
  `ticket_page: off` too: a lane parked on a `plan_approval` makes its page anyway, because
  the owner approves the plan from it (`<implement>/reference/ticket-page.md`, "The plan for
  approval").
- Design sessions: `<root>/deliver/design/*.md`, and nothing else of theirs
  (`reference/design.md`, "Reading it back"). Merged → its tickets are checked again, and a
  parked question it answered is closed.
- Daily CI: `gh issue list --label daily-ci-failure --state open`.
- Spend today: `usage.csv` rows ended today plus running lanes' latest `usage collect`.

## 2. Groom

- New owner answers from GitHub: record them exactly as `answer` does (`feedback.md`).
- Tickets that became ready (`graph.sh`), and readiness gaps you can fill from files.
- Design: tickets not ready on R6, and parks that need something drawn, get one design offer
  per set of screens (`reference/design.md`, "When to offer one"); never one already offered
  or in progress.
- Follow-ups (`autonomy.yaml` → `follow_ups`): with `ticket`, a lane's `ticket` events are
  issues that must carry `follow_up_label` and sit in the board's triage/backlog column, never
  in a goal's scope until the owner adds it; with `ask`, the lane's question is in the inbox
  like any other; with `list_in_pr` (the default) there is nothing to groom.
- An open `daily-ci-failure` issue: pause auto-merge with `state.py now --auto-merge paused
  --auto-merge-reason "daily-ci-failure #<n>"`, notify the owner once, and treat the issue as
  the top ready ticket (it is a bug on the default branch). When it closes, `state.py now
  --auto-merge on`.

## 3. Select

Goal by goal, in the goals file's order (the Now goals it delivers): free slots × ready
tickets of that goal, which must be grounded (`reference/goals.md`), longest `tail` first,
not overlapping a running lane's files (any goal's), not already in another goal's lane,
within budget. The slots and the room come from
`python <skill>/scripts/state.py plan --repo <repo> --slots <slots> --wip <lanes> --free
<free slots from slot.sh list> --ready <label>=<ready count> …` (`slots` and `lanes` from `python <harness>/scripts/machine.py show`): `lanes` holds across
every goal's running lanes (a `next` session's too), a goal pinned to slots (`slots:` in the
goals) runs only there, and an unpinned goal never takes a slot another goal pins. Parked lanes whose
decisions are all answered come first: they resume in their own worktree. A lane parked on `merge_approval` resumes only on
an answer that begins `changes:` (`feedback.md`, `answer`): that is a resume to address the
note, never a merge. Without one it stays `waiting-merge`, and the tick only watches its
PR: merged by the owner → end the lane (`dispatch.md`). Nothing new is dispatched while
dispatching is stopped or the day's budget is reached.

## 4. Dispatch

`reference/dispatch.md`, for each selected ticket or resumed lane: its model chosen and
recorded, its worktree prepared (a slim session), then started.

## 5. Report

- Record what changed with `scripts/state.py` (`reference/state.md`, "Writing `state.md` and
  `lanes.csv`"): one `lane` call per changed lane with its `--log` line, `log` for events that
  change no lane, `now` with its typed options for Now lines. Never edit those by hand or type a time. The
  spend is `now --spend <usd> --limit <spend.per_day_usd>`; when it reaches the limit, `now
  --dispatching budget` (back to `now --dispatching on` on the next day's first tick, unless
  dispatching was stopped).
- Publish each ticket page `due` listed (`<implement>/reference/ticket-page.md`, "Publishing
  it"; the same link each time; a `words: due` line first goes through the repo's
  `humanize_skill` in a subagent, "Plain words"), after the lane calls above so it shows where the lane now
  stands, and before the dashboard refresh so the Lanes table links it.
- Update `inbox.md` (new parks, rendered from their question records), then put new items
  to the owner to click (`feedback.md`, "Asking the owner"). A `plan_approval` renders only
  once its plan page above is published and linked (`run.sh plan-page <n> --link …`), and
  carries the link.
- `goals.csv`: `python <skill>/scripts/dashboard.py goals --repo <repo>`, only on a pass that
  does not refresh the dashboard (the refresh writes it).
- **Goal done?** For each goal it delivers: when every in-scope ticket is closed, run each `check:` in `done_when` on an
  up-to-date default branch (through `budget.sh` with a harness). All met → mark the goal
  `done` in the goals (owner confirms; then `goals.py sync --source director`, which records
  the tickets it delivered), write the summary (`feedback.md`), offer to delete its pages
  (`feedback.md`, "Cleaning up a done goal's pages"), take it out of Now
  (`state.py now --drop-goal <label>`), and add the next active goal
  (`state.py now --add-goal <label>`) only with the owner's yes. Neither needs a pull request.
  The other goals delivered side by side carry on.
- **Development log.** A goal done, or an epic whose children are now all closed, is a
  milestone: offer a chapter ("add a development-log chapter for <goal or #epic>?") with the
  `devlog` skill (`<skill>/../devlog`, `reference/milestones.md`). Draft it only on the
  owner's yes; never publish an unapproved chapter. With `devlog: publish` in `autonomy.yaml`,
  publish it as the skill's "Publishing without a yes" says and tell the owner in one line.
- Notify the owner (`feedback.md`) for: a new park, a failed lane, a red daily CI, a goal
  done. Nothing else interrupts them.
- Refresh the dashboard (`reference/dashboard.md`) on every pass that changed anything; its
  one command also writes `goals.csv` and collects this session's own usage.
- `Last tick`: add `--tick` to the pass's last `state.py` call (or
  `python <skill>/scripts/state.py now --repo <repo> --tick`).
- **Context.** Last, `run.sh usage context --limit <context_limit.director>`; `over` → hand
  over to a fresh session (`reference/state.md`, "Short sessions").
