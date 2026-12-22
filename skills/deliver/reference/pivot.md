# `/deliver pivot` and `/deliver stop`

## pivot — priorities changed

The owner says it ("G2 before G1", "drop the export work") or has edited the goals.

1. **The new order.** If the owner said it in chat, show the edit to the goals and write it
   on their yes, then `goals.py sync --source director`. Never reorder goals yourself. A goal
   that is no longer wanted is set `dropped`, not deleted, so its history keeps its place.
2. **The new path.** `graph.sh` for the new top goal's epics; readiness, waves and an estimate
   as `launch.md` steps 2–6 (questions up front included).
3. **Lanes in flight**, each one of:
   - **finish** — its ticket is still in scope, or it is in review or has a PR (sunk work,
     little left);
   - **park** — out of the new scope for now: `ROLE=director run.sh park <n> <slice>
     pivot-<date>`; the lane's session is told to stop (send it a message if the app allows,
     else the owner closes it); worktree and branch kept, resumable later;
   - **stop** — no longer wanted: park it as above and propose closing the issue (the owner
     closes it).
4. **One proposal:** new goal order, the new waves and critical path, what each lane does,
   tickets to raise or cut, every new question, and the estimate. On approval: apply,
   record a `pivot` line in `state.md`'s Log (`scripts/state.py`; each lane's new status with
   `state.py lane`), emit `director pivot`, dispatch.

Several goals delivered side by side: a pivot touches only the goals it changes, and the
others keep their lanes and slots. A goal paused, dropped or done leaves the Now goals
(`state.py now --drop-goal <label>`); a goal made active beside the others joins them
(`--add-goal <label>`, `--by next` when `/deliver next` sessions will pick it).

## stop — pause everything

Set `Dispatching: stopped` (`python <skill>/scripts/state.py now --repo <repo> --dispatching stopped --log "stop"`), park every running lane as in step 3 (`stop-<date>`), and tell
the owner which sessions to close. Nothing is lost: `run.md` and the worktrees keep each
lane's place. `/deliver start` resumes (a fresh launch proposal that reuses the parked
lanes' briefs and answers).
