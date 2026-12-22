# Reference: the director's state (`<root>/deliver/`)

Outside the repo, beside `/implement`'s run directories (`<root>` = `run.sh root`). The
director reads these at the start of every invocation and writes them at the end. They are
its only memory; a fresh session resumes from them.

```
<root>/deliver/
  state.md     the plan of record: the goals being delivered, approved waves, lanes (each with
               its goal), auto-merge pause, log
  state.json   the Now section's fields for machines (written by scripts/state.py)
  inbox.md     open owner decisions, newest last, each with its question and what it holds
  digest.md    the latest daily digest (overwritten)
  goals.csv    one row per goal, for the dashboard (written by scripts/dashboard.py)
  lanes.csv    one row per lane, for the dashboard (written by scripts/state.py)
  director-sessions.tsv   the sessions that ran as the director (run.sh director-session): ts,
               session, goal (label), goal_uid; their calls are the director's own usage,
               never a slice's
  design/<topic>.md   one per design session, written by it (the ui-design skill's
               reference/files.md); the director only reads them (reference/design.md)
```

## Writing `state.md`, `lanes.csv` and `state.json`

Lane rows, Now lines and Log lines are written by `<skill>/scripts/state.py`, never edited by
hand and never with a script made up on the spot. It takes every time from the clock, so no
command accepts one and a Log line that starts with a time is refused. `Waves` and
`inbox.md` are still written by hand (`inbox.md` from `questions.py render --as inbox`).

```sh
# one lane's row, in state.md and lanes.csv together; pass only what changed
python <skill>/scripts/state.py lane --repo <repo> --issue <n> [--goal <label>] [--slice <s>] [--lane <k>] [--slot <k>] \
  [--status running|parked|waiting-merge|handover|done|stopped] [--on <decision ids>] [--stage <s>] \
  [--session <id>] [--name <session name>] [--pr <n>] [--model sonnet|opus] [--reason "<short>"] \
  [--log "<line>"] [--tick]
python <skill>/scripts/state.py log --repo <repo> "<line>" ["<line>" ...] [--tick]
# the Now lines and their state.json fields, together; pass only what changed
python <skill>/scripts/state.py now --repo <repo> [--goal <label>|none] \
  [--add-goal <label>]... [--drop-goal <label>]... [--by director|next] \
  [--launch proposed|approved|none [--proposal <file in deliver/>]] \
  [--auto-merge on|off|paused [--auto-merge-reason "<cause>"]] \
  [--dispatching on|stopped|budget] [--spend <usd>] [--limit <usd>] [--log "<line>"] [--tick]
# read only: they write nothing
python <skill>/scripts/state.py lanes --repo <repo> [--goal <label>] [--status running[,parked…]] [--by-goal]
python <skill>/scripts/state.py busy --repo <repo> --goal <label> [--slot <k>] [--session <id>]
python <skill>/scripts/state.py plan --repo <repo> --slots <n> [--wip <lanes>] [--free <k,k>] [--ready <label>=<n>]...
```

- A new row needs `--lane` and `--status`; `--slot` is the lane number unless said, `slice`
  the issue. Rows are one per issue and slice: pass `--slice` when an issue has several.
- **A lane belongs to one goal.** A new row takes `--goal`; without it, the one goal in Now
  (refused when there are several). A row keeps its goal; moving a lane that is not `done`
  or `stopped` to another goal is refused. `goal_uid` is looked up from the label.
- `Stage` is read from the run's `run.json` (`run-<slice>.json`) unless `--stage` is passed.
- `Since` is when the lane entered its status: it moves when the status changes, and only then.
- `--log` puts the event's Log line in the same call; `--tick` writes `Last tick`.
- **Goals side by side.** The Now section lists every goal being delivered, in the goals
  file's order (their priority): `--goal <label>` makes it the only one (`none`: no goal),
  `--add-goal` adds one beside the others, `--drop-goal` takes one out (its goal is done,
  paused or dropped). `--by` says who picks its tickets: `director` (the default: `start`
  and `tick`) or `next` (`/deliver next` sessions; the director dispatches none of it). Each
  goal's slot pins are read from its `slots:` in the goals (`reference/goals.md`) whenever
  the goals are written.
- `lanes`, `busy` and `plan` only read. A lane row without a goal (written before lanes
  recorded theirs) is read as its run's `run.md` `Goal:`, else the first goal in Now.
  `lanes` prints the lanes as TSV with their goal (`--by-goal`: one line of counts per goal).
  `busy` says what stops a session picking a goal's next ticket (exit 3, a reason a line):
  the director delivering it (`--by director` and a tick in the last hour), a lane of that
  goal `running` in another session, or `--slot` pinned to or held by another goal; lanes
  of other goals in other slots never count. `plan` is the director's room: free slots
  (`--free` from `slot.sh list`, else those no running lane holds), the machine's lanes across every
  goal's running lanes, and for each goal it delivers the slots it may use (its pins, else
  any slot no other goal pins); with `--ready <label>=<n>` it says how many to dispatch on
  which slots, goal by goal in priority order.
- `now` takes typed options only (`--set` is refused). `--auto-merge paused` needs
  `--auto-merge-reason`; `--dispatching budget` and `stopped` write the Now line's documented
  words; `--spend` records today's UTC date with the amount. A Now line no option touches keeps
  its words.
- Every call writes `state.json` by writing a temporary dot-file and renaming it, in the same
  call that changes `state.md`. The first call on a folder without a `state.json` fills it
  from `state.md`'s Now section: the only time `state.md` is read for it.
- A missing `state.md` is created in the layout below. A refused call changes no file.
- Without Python 3.9+, edit `state.md` and `lanes.csv` by hand and take each time from
  `date -u +%Y-%m-%dT%H:%M:%SZ`, never from memory. `state.json` is then not written, and
  Bridge shows the last one.

`goals.csv` is written from the goals by `<skill>/scripts/dashboard.py` (`goals`, or as
part of `refresh`: `reference/dashboard.md`). The goals themselves and their history are in
`<root>/goals/` (`reference/goals.md`), written only by `goals.py` and confirmed edits.

## `state.md`

```markdown
# Delivery — <owner/name>

## Now
- Goal: G1 — <outcome>            <!-- the goal being worked; with several, one line:
  - Goals: G3 — <outcome> · G5 — <outcome> (next; slot 2)   (who picks when not the director, its pins) -->
- Launch: proposed|approved <date> (proposal: launch-<date>.md)
- Auto-merge: on | off | paused (<reason>, e.g. daily-ci-failure #<n>)
- Dispatching: yes | stopped (/deliver stop) | budget reached for <date>
- Spend today: $<est> of $<per_day_usd>
- Last tick: <ts>

## Waves
1. #501, #502, #504   <!-- from the approved launch; later waves refreshed by graph.sh -->
2. #503
Cut by min-scope: #507, #509

## Lanes
| Lane | Goal | Issue | Slice | Session | Model | Stage | Status | Since | PR |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | G1 | #501 | 501 | <session name/id> | sonnet (M, standard tier) | build | running | <ts> | |
| 2 | G1 | #502 | 502 | <…> | opus (owner) | plan | parked: D-502-1 | <ts> | |

## Log
- <ts> <one line per event: dispatch, park, answer, merge, pivot, goal edit>
```

## `state.json`

The Now section's fields as data, for Bridge, which reads no Markdown. Written only by
`state.py`; agents never edit it. The schema is `skills/deliver/schema/state.schema.json`,
with examples in `skills/deliver/schema/examples/` (`dispatching`, `stopped`,
`budget-reached`, `auto-merge-paused`, `fresh`).

```json
{
  "schema": 1,
  "writer": { "skill": "deliver", "version": "1.16.0" },
  "repo": "Owner/app",
  "goal": { "label": "G2", "uid": "01KABCDEFGHJKMNPQRSTVWXYZ0" },
  "goals": [
    { "label": "G2", "uid": "01KABCDEFGHJKMNPQRSTVWXYZ0", "slots": [], "by": "director" },
    { "label": "G5", "uid": "01KABCDEFGHJKMNPQRSTVWXYZ5", "slots": [2], "by": "next" }
  ],
  "launch": { "status": "approved", "at": "2026-12-04T09:30:00Z", "proposal": "launch-2026-12-04.md" },
  "autoMerge": { "on": true, "reason": null },
  "dispatching": { "on": true, "reason": null },
  "spendToday": { "usd": 42.5, "limitUsd": 250, "date": "2026-12-07" },
  "lastTick": "2026-12-07T10:15:00Z",
  "updatedAt": "2026-12-07T10:15:00Z"
}
```

(The file itself is laid out by `json.dumps(indent=2)`, one value per line.)

| Field | Meaning |
| --- | --- |
| `schema`, `writer`, `repo` | the schema version (a reader refuses a higher one), the skill and its version, `owner/name` |
| `goal` | `{label, uid}` of the first of `goals` (the highest priority), for readers that know one goal; null when none |
| `goals` | every goal being delivered side by side, in the goals file's order: `{label, uid, slots, by}`; `slots` its harness slot pins (empty: any slot no other goal pins), `by` who picks its tickets (`director` or `next`). A file without it is read as its `goal`, by the director |
| `launch` | `{status: proposed or approved, at, proposal}`; null before a proposal. `at` is a date-time, or a bare date when filled from an older `state.md` |
| `autoMerge` | `{on, reason}`: `reason` is the pause cause (e.g. `daily-ci-failure #4`); null when on or turned off |
| `dispatching` | `{on, reason}`: `reason` is null when on, else `stopped` or `budget` |
| `spendToday` | `{usd, limitUsd, date}`: `date` is the UTC day the spend was recorded for; a reader treats a past date as stale |
| `lastTick` | UTC date-time of the director's last tick; null if never |
| `updatedAt` | when `state.py` last wrote the file: every call, so it shows the director is alive |

An unreadable file is kept as `state.json.unreadable` and rebuilt from `state.md`; one with a
higher `schema` makes `state.py` stop without writing.

## `inbox.md`

One block per open decision, printed by
`python <implement>/scripts/questions.py render <root>/<n>/questions/<id>.json --as inbox`
from the lane's question record (`implement`'s `reference/questions.md`, "The record"), never
typed. The record is the source: Bridge reads the records, and `inbox.md` is the view for
chat and for people reading files.

```markdown
### D-502-1 · #502 · user_visible_behaviour_not_in_ac · asked <ts>
**D-502-1. <question>**
*Context:* …
- **a) …** (recommended)
  - ➕ …
  - ➖ …
- **b) …**
  - ➕ …
  - ➖ …
*Holds:* lane 2 (#502), and #503 after it
Answer: in Bridge, `/deliver answer D-502-1 a` (or your own words), or reply on #502.
```

A merge approval names both ways on, and only the second is an answer:

```markdown
### D-511-3 · #511 · merge_approval · asked <ts>
**Merge #<pr>?** Risk HIGH: <failed checklist lines>
- **merge** — merge it yourself: `gh pr merge <pr> --<method> --delete-branch`
- **changes** — send it back to the lane: it addresses your note on the same PR, re-runs
  every check, and asks the risk check again (HIGH again → a new merge approval)
*Holds:* lane 3 (#511)
Answer: merge the PR, or `/deliver answer D-511-3 changes: <what to change>`, or reply
`changes: <what to change>` on #511.
```

A question handed to a design session carries one more line, `Design session: <topic>`,
until it is answered (`reference/design.md`).

Answered blocks are removed; the answer lives in the lane's `run.md` and `decisions.csv`.
A merge approval's block is removed when the PR is merged or the `changes:` answer is
recorded.

## `goals.csv` and `lanes.csv`

```
repo,id,outcome,status,epics,checks_met,checks_total,updated,uid,lanes_running,lanes_parked,lanes_waiting,lanes_done
repo,lane,slot,issue,slice,stage,status,since,session,pr,model,model_reason,goal,goal_uid,page
```

`id` is the goal's label, `uid` its permanent id (blank before the goals are moved).
`epics` as `#120 #135`. `goals.csv` ends with `lanes_running`, `lanes_parked`,
`lanes_waiting` and `lanes_done`: the goal's lanes by status, so goals delivered side by side
each show their own progress (they never move `updated`). A lane's `goal` is its goal's
label and `goal_uid` its uid (blank on rows from before lanes recorded their goal). `status` for a lane: `running`, `parked`, `waiting-merge`,
`handover`, `done`, `stopped`. `model` is `sonnet` or `opus`, `model_reason` the short reason
recorded with the `model_choice` decision (`dispatch.md`). `page` is the issue's published
ticket page (`<root>/<n>/ticket/page.json`; the `implement` skill's
`reference/ticket-page.md`), filled by `state.py` and the rollup, blank without one.
`usage.py rollup` copies both files into the dashboard's data.

## Short sessions

A session re-reads its whole context on every call, so a long one pays for its history
again and again (a director at ~390K context per call; lanes growing from ~83K to ~164K).
These files are the whole memory, so a fresh session loses nothing: when the director passes
`autonomy.yaml`'s `context_limit.director`, it hands over.

**The director**, at the end of every invocation, after writing its files:
`REPO=<repo> bash <implement>/scripts/run.sh usage context --limit <context_limit.director, default 200000>`.
On `over`:

1. Make sure `state.md` (Now, Lanes, Log), `inbox.md` and `lanes.csv` are written, and collect
   its own usage (`run.sh usage director --repo <repo>`).
2. Stop this session's loop if it runs one (no further wake-up).
3. **Cut loose the sessions that must outlive this one.** Archiving a session also archives
   the finished (idle) sessions it started, a parked lane's included. Where the app has session
   tools, detach to top level each session this one started whose work isn't over: lanes not
   `done`, design sessions and sessions offered to the owner (desktop: `list_sessions` with
   `linked`, then `detach_session`).
4. Log it, with this session's id (desktop: `get_session` `self`):
   `python <skill>/scripts/state.py log --repo <repo> "hand-over: director context <k> tokens; predecessor <session id>"`.
   A session from step 3 that is still nested under this one because the app refused is added
   to the line: `; still nested: <session ids>`.
5. Continue in a fresh session: where the app has a session tool, start one in this project
   with the prompt `/loop /deliver tick` (or the command the owner was running) and the title
   `Director · <repo name>`, and tell the owner its link; otherwise tell the owner to run that
   prompt in a new session. Start it outright, not as a suggestion card, and never in this
   session's own worktree: the app won't detach either kind. Never two directors at once: the
   new one starts only after steps 1–4. This session then ends its turn and does nothing more
   (a session still working can't be archived).

**Taking over** (the new director, in an app with session tools). This is you when the Log's
latest `hand-over:` line names a predecessor that is the session that started this one
(`get_session` `self`, `parentSessionId`) and no later line says `predecessor <id> archived`
or `predecessor <id> kept`. Archiving that one session is the owner's standing instruction.

1. **Detach first**, before any other work: `detach_session` `self`, so this director is top
   level, not nested under the old one.
2. Do the invocation as usual.
3. **Then archive the predecessor**, at the end of that first invocation, when its turn has
   long ended: `archive_session <predecessor id>`. Log `predecessor <id> archived`.

**Ask the owner when the app refuses** either call (or the owner declines its approval card):
say which call, the app's reason, and link the session to act on, then ask how to go on. Log
`predecessor <id> kept: <reason>`, don't retry unless they say so, and keep ticking.

- Detach refused: **don't archive**, since archiving the old director would take this one with
  it. The owner can use "Detach to top level" in the sidebar.
- The hand-over line says `still nested:` → don't archive either; name those sessions.
- Archive refused (the old director is pinned, open on screen, still working or holds unsaved
  changes): the owner closes or unpins it and says to retry, or archives it themselves.

**A lane** never hands over: it runs its slice in one session and Claude Code compacts it near
the model's window (the `implement` skill's `reference/lane.md`, "Long sessions").

Bridge, a separate companion app that is not part of this repository, reads these files and
runs these commands. Nothing here needs it.
