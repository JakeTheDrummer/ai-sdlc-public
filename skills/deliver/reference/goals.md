# Reference: the owner's goals (`<root>/goals/`)

The owner's steering file. `/deliver` works on the `active` goals, highest first, and
nothing else; a pivot is an edit to this file (or `/deliver pivot`, which edits it). Several
goals may be `active` at once: each is delivered side by side with its own lanes (and, if
pinned, its own harness slots), and the machine's lanes and spending limits hold across all of them. Written
first by `/deliver goal` (or `/product-design`'s constitution stage), always confirmed by the
owner before it is saved.

Goals say what the owner wants next, until it is done or they change their mind. They are
about delivering the project, not part of it, so they live **outside the repository**, beside
the director's other files (`<root>` = `REPO=<repo> bash <implement>/scripts/run.sh root`),
and change without a pull request. How many lanes run and what they may
spend are each machine's own settings (`<harness>/reference/machine.md`).

```
<root>/goals/
  goals.yaml      the current goals (below)
  history.jsonl   append-only: everything that has happened to every goal
  ids.tsv         uid, id, created: every goal ever, for scripts that only need the lookup
  backup-<time>/  the files as they were before a `goals.py backfill --apply`
```

```yaml
# Ordered: the first goal is worked first. Only the owner reorders.
goals:
  - uid: 01JEX4M8Q2T5V7W9Y1Z3A5B7C9  # permanent; written by goals.py, never edited
    id: G1                         # the label people use; never reused
    outcome: Customers can export their invoices as PDF     # what a person can do when it's done
    done_when:                     # checks the director can verify; all must hold
      - "#120 closed"              # an issue closed
      - "check: npm run e2e -- --grep invoice-export"   # a command that must pass on the default branch
    requirements:                  # the owner's words, numbered (reference/shaping.md)
      - id: R1
        text: Customers can download any invoice as a PDF
        covered_by: [121, 122]     # issues that deliver it
      - id: R2
        text: The PDF matches the invoice on screen
        covered_by: [123]
    untracked: []                  # requirements the owner explicitly let go without a ticket:
                                   #   - {id: R3, reason: "<owner's words>", date: 2026-12-03}
    coverage_confirmed: 2026-12-03 # the owner confirmed this ticket set is what they asked for
    epics: [120, 135]              # parent issues whose children make up the work
    min_scope: true                # schedule only children the done_when checks need
    ignore_dependencies:           # links the owner overruled for this goal
      - {issue: 122, on: 110, reason: "use the payment sandbox, not the live provider"}
    status: active                 # active | paused | done | dropped
  - uid: 01JEX4M8Q2W1C3D5F7H9K1M3P5
    id: G2
    outcome: Admins can see a monthly usage report
    epics: [150]
    slots: [2]                     # optional: the harness slots its lanes run in (pinned);
                                   #   no other goal's lane uses them. Without it: any free
                                   #   slot no other active goal pins
    status: active                 # a second active goal runs side by side with G1
```

## Identity

- **`uid`** is a ULID (26 characters, sortable by when it was made). `goals.py sync` writes
  it the first time it sees a goal; nobody types one. It never changes, is never reused, and
  is what every record points to: `run.md` (`Goal uid:`), `events.jsonl`, `usage.csv`,
  `director.csv` and `director-sessions.tsv` (`goal_uid`), `goals.csv` (`uid`).
- **`id`** (G1, G2…) is the label for people: "G2 before G1", `--goal G2`, `Goal: G2`. It is
  unique in the repository and never reused, even after its goal is removed or dropped. It
  may be renamed; the history records that.
- A goal that is no longer wanted is set `dropped` (or removed); its `uid` and history stay.
- `goals.py resolve --repo <repo> <label>` prints a goal's uid.

## `history.jsonl`

One JSON object per line, appended, never rewritten (read it sorted by `ts`):

| Field | Meaning |
| --- | --- |
| `ts` | when it happened: the clock, or the commit's time for an event rebuilt from git. For a hand edit, when it was noticed |
| `uid`, `id` | the goal, and its label then |
| `event` | `created`, `edited`, `activated`, `paused`, `done`, `dropped`, `removed`, `imported` |
| `status` | the goal's status after the event |
| `source` | what recorded it: `shaping`, `director`, `bridge`, `tick`, `import`, or `git <sha>` |
| `definition` | the goal's block from `goals.yaml`, word for word, after the event (empty for `removed`) |
| `tickets` | on `done` and `dropped`: `[{issue, pr}]` delivered under the goal, from `usage.csv` (a ticket closed without a lane is not listed) |

## `goals.py` — the only writer of history

```sh
python <skill>/scripts/goals.py sync --repo <repo> --source <shaping|director|bridge|tick> [--dry-run]
python <skill>/scripts/goals.py backfill --repo <repo> [--apply]
python <skill>/scripts/goals.py resolve --repo <repo> <label|uid>
python <skill>/scripts/goals.py where --repo <repo>     # the goals file the skills read
python <skill>/scripts/goals.py active --repo <repo>    # the active goals, highest first: label, uid, slots, epics, outcome
```

- **Whoever edits `goals.yaml` runs `sync` straight after**, with its own `--source`. It adds
  missing uids, then appends one event for each goal whose definition changed since the last
  recorded one (named for its new status if that changed, `edited` otherwise) and `removed`
  for a goal gone from the file. A second run adds nothing.
- It refuses, changing nothing: a label another goal has used, a goal with no uid whose label
  belongs to a recorded goal (put its `uid:` back), two goals with one uid or label, a uid it
  did not make.
- **Every tick runs `sync --source tick` first.** An event it records was not made through a
  confirmed edit (a hand edit, or something that should not have written there): show the
  owner what changed and act on it only after their yes, above all before running a new or
  changed `check:` command.

## Moving goals out of a repository: `goals.py backfill`

For a repository that still keeps `.claude/product/goals.yaml` (goals from before ai-sdlc
2.17.0). `backfill` prints its plan; on the owner's yes, `--apply` gives each goal a uid,
rebuilds the history from git, links the ledgers to the uids, writes `<root>/goals/goals.yaml`
(backing up what it changes to `<root>/goals/backup-<time>/`) and prints the repository's
one PR: delete the old file and set its `wip_limit` and `budget` on this machine (`machine.py set`). Re-running
it changes nothing. A `goals.yaml` in a repository after the move is reported, never read.

## `/deliver goal "<what the owner wants, in their words>" [--epic #n] [--from <design doc>]`

The one way from what the owner wants to goals and tickets. Shape it with the owner as
`reference/shaping.md` says: play back and split into goals, settle what shapes the scope, map
every requirement to tickets, close the gaps with new or amended tickets, get the owner's
confirmation that the ticket set is what they asked for, then propose `done_when` and write
the goal(s). `--epic` only says where to start looking; `--from` starts from a
`/product-design` document's numbered requirements.

## Rules

- **No goals yet** is a valid state: `goals: []` (or no file at all). `dashboard`, `status`
  and `goal` work; `start` and `tick` have nothing to dispatch and say so.
- **Goals still in the repository** (`.claude/product/goals.yaml`, no `<root>/goals/`):
  offer the move (`backfill`, above) once per session.
- `done_when` entries are `"#<n> closed"` or `"check: <command>"`. A goal with no
  `done_when` is not dispatchable: ask the owner for one.
- **Goals side by side.** Every `active` goal can be worked at once, each with its own lanes:
  a lane records its goal (`reference/state.md`), `/deliver next --goal <label>` looks only
  at that goal's lanes, and the director's `start`/`tick` fill free slots goal by goal in
  this file's order. `slots: [k]` pins a goal to harness slots (the owner's choice, e.g. a
  second goal kept to slot 2 while the first runs in slot 1); two active goals pinning one
  slot is a mistake `goals.py active` warns about (the first keeps it). A ticket is worked
  by one goal at a time: one already in another goal's lane (not `done`) is skipped.
- **A goal is dispatchable only when it is grounded:** every requirement has `covered_by`
  issues or an `untracked` entry the owner gave, and `coverage_confirmed` is set. Otherwise
  `/deliver start` and `tick` take it back to shaping (step 3 of `reference/shaping.md`).
  A goal written before requirements existed is shaped from its outcome the first time it is
  started.
- `ignore_dependencies` is passed to `graph.sh` (`--ignore <issue>:<on>`); each entry keeps
  the owner's reason.
- `min_scope: true`: a child of an epic is scheduled only if a `done_when` check needs it or
  another scheduled ticket `Depends on` it. The rest stay on the board, unscheduled, and are
  listed as "cut by min-scope" in the launch proposal and the summary.
- Costs are API-equivalent estimates from the usage ledger (`run.sh usage`), not bills.
- Never edit `goals.yaml` without the owner's confirmation in chat, never edit a `uid`, and
  run `goals.py sync` after every edit. Record each change as a one-line entry at the end of
  `<root>/deliver/state.md`'s Log (`scripts/state.py log`). Lanes never touch `<root>/goals/`.
- The goals are on this machine only: a cloud session cannot read them, and nothing backs
  them up unless the owner does.
