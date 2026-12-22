# `/deliver next [#n] [--goal <label>] [--lane]` — one ticket on a goal's path, in this session

The light way to work through a goal when one ticket runs at a time (one lane on this machine, or
simply the owner at the keyboard): no director session, no `/loop`, no dispatch. `next` picks
the ticket the director would pick, builds it **in this session** with `/implement`, and
stops at its PR. The next ticket starts in a fresh session with `/deliver next` again.

Several goals can be `active` at once, each worked side by side in its own sessions (often
its own harness slot): `next --goal G5` in one session and `next --goal G3` in another never
contend, because each looks only at its own goal's lanes.

It is not a director session: skip Step 0 items 3's `director-session` and 5 (this session's
usage belongs to the slice), and "Delivery work only" does not apply. It keeps the director's
files current, so `status`, `dashboard`, `start` and `tick` carry on from them later. This
file is all of `/deliver` that `next` needs: don't load the other references.

## Steps

1. **Which goal, and is it free?**
   - The goal: `--goal <label>`; else the goal of `#n` when given (the active goal whose
     epics hold it); else the only active goal (`goals.py active --repo <repo>`). With several
     active and none named, ask the owner which one, as a radio dialog of the active goals in
     priority order (recommended: the first one `busy` below finds free). When nobody can
     answer (a scheduled run), take that first free one and say so in one line.
   - This session's slot: with a harness, the slot of the folder it runs in (`REPO=<repo> bash
     <harness>/scripts/slot.sh which <folder>`), else none.
   - `python <skill>/scripts/state.py busy --repo <repo> --goal <label> [--slot <k>] --session
     <this session's id>`. Exit 3 → say its reasons in one line and stop: the director
     delivers this goal (it ticked in the last hour and picks its tickets), a lane of **this
     goal** is `running` in another session, or the slot is pinned to or held by another goal.
     Lanes of other goals, in other slots, are not in the way. (`--lane` runs elsewhere are
     lanes; a waiting-merge PR is not.)
2. **Catch up** (cheap, from files). `goals.py sync --repo <repo> --source tick`: an event it
   records is an edit nobody confirmed → show the owner what changed and wait for their yes
   (above all before a new or changed `check:`); a refusal → tell them and stop. Then each of
   **this goal's** lanes that is not `done` (`state.py lanes --repo <repo> --goal <label>`):
   - **PR merged** (`gh pr view <pr> --json state`) → end it: if `run.json`'s `outcome` is not
     `done`, `ROLE=director <implement>/scripts/run.sh merged <n> <slice> <pr> owner`; withdraw
     its open question records (`questions.py open --run-dir <root>/<n> --slice <slice>`, each
     `questions.py withdraw <f> --reason "PR #<pr> merged"`, then `questions.py sync-run
     <root>/<n>`); release its slot; remove its worktree only when clean and not a slot's
     fixed one; `state.py lane --repo <repo> --issue <n> --status done --pr <pr> --log "<why>"`.
   - **Parked, every decision answered** → it is the next ticket (resume it, step 7).
   An open `daily-ci-failure` issue is the next ticket before anything else, for whichever
   goal's session meets it first (one lane fixes it; `busy` keeps the others off it).
3. **Goal done?** Every in-scope ticket closed → run each `check:` in `done_when` on an
   up-to-date default branch. All met → on the owner's yes mark the goal `done` in the goals
   and `goals.py sync --source director`, `state.py now --repo <repo> --drop-goal <label>`,
   write the summary (`feedback.md`, "Goal summary"), offer to delete the goal's pages
   (`feedback.md`, "Cleaning up a done goal's pages"), offer a development-log chapter
   (`devlog` skill), and stop.
4. **Pick.** `#n` given → that ticket (say if it is not ready or not on the goal's path).
   Otherwise `REPO=<repo> bash <skill>/scripts/graph.sh --epic <e> [--epic …]` for **this
   goal's** epics, with `--ignore <issue>:<on>` per `ignore_dependencies`; with `min_scope:
   true` keep only tickets a `done_when` check names and what they depend on. Skip a ticket
   that already has a lane not `done` (`state.py lanes`, any goal): another goal's session is
   on it. The first `ready` line left is the one (sorted longest `tail` first). Open questions
   with an explainer page: read its answers first (`implement`'s `reference/questions.md`,
   "Answers given on the page"). Check it against
   `<implement>/reference/ready.md`: fill what files settle, ask the owner the rest in **one**
   round (`<implement>/reference/questions.md`). Nothing ready → say what blocks the goal
   (the blocked tickets and their open dependencies) and stop.
5. **Budget.** Today's spend (`usage.csv` rows ended today, every goal's) at
   this machine's limit (`python <harness>/scripts/machine.py get spend.per_day_usd`) → say so and stop, unless the owner says go on.
6. **Say it and record it**, one line to the owner: `Next: #<n> <title> — <goal>, <size>,
   unblocks <tail>` (and why, when it was not the first ready line). Then, in one Bash call:
   `run.sh issue <n>`; `Goal: <label>` and `Goal uid: <uid>` in its `run.md` State (`goals.py
   resolve --repo <repo> <label>`);
   `state.py now --repo <repo> --add-goal <label> --by next` when the Now section doesn't
   list the goal yet (it lists every goal being delivered; never `--goal`, which would drop
   the others);
   `state.py lane --repo <repo> --issue <n> --goal <label> --lane <slot or 1> --status running
   --session <this session's id> --name next --log "next #<n> (<label>)"`.
   With `ticket_page: on` in `implement.config.json`: `run.sh issue <n> --load` in that call,
   then publish the first ticket page (`<implement>/reference/ticket-page.md`, "Publishing
   it") and put its link at the end of the `Next:` line. The run re-makes it at each stage;
   publish it whenever a step prints `ticket page: re-made`.
7. **Build it here.** Run the `implement` skill with `<n>` (the owner approves at its
   gates, the plan only after it is published whole on the ticket page and linked:
   `<implement>/reference/ticket-page.md`, "The plan for approval"), or with `<n> --lane --goal <label>` when `--lane` was given or `autonomy.yaml` has `next_mode: lane` (the gatekeeper and
   risk agents decide; anything only the owner can settle parks it, and `next` ends there).
   Everything `/implement` records (marks, events, decisions, usage) is recorded as usual.
8. **At the PR** (or a park): `state.py lane --repo <repo> --issue <n> --status
   waiting-merge|parked|done --pr <pr> --log "<what happened>"`. Tell the owner the next
   ticket starts in a **fresh session** with `/deliver next --goal <label>` (with the ticket
   page's link, when there is one), and stop.
   **After a merge** (here, or one step 2 found): refresh the dashboard when the repo has one
   (`<root>/dashboard.json`; `reference/dashboard.md`). A goal's or epic's last ticket, or a UI
   feature delivered, is a development-log milestone: offer the chapter, or publish it with
   `devlog: publish` (the `devlog` skill). A merge seen in step 2 re-makes the merged
   lane's page: publish it there.
