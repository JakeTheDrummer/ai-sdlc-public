# /deliver

The director for agentic delivery. You define the product and set goals; `/deliver` turns
the top goal into tickets on the shortest path, runs them in parallel as unattended
`/implement --lane` sessions, each in its own isolated slot (`/harness`), and brings back only
what you must decide. Several goals can be active at once: each runs side by side with its
own lanes (a goal can be pinned to harness slots with `slots:`), and the machine's lanes and the
budget hold across them.

| Command | Does |
| --- | --- |
| `/deliver goal "<what you want, in your words>"` (or `--from <design doc>`) | the one way into planning: shape it into goals with you, step by step, grounded in epics and issues: missing tickets drafted with `/pm` and raised in one approval, the set confirmed by you, then written to your goals, kept outside the repo ([how](reference/shaping.md)) |
| `/deliver next [#n] [--goal <label>] [--lane]` | one ticket at a time, no director: catch up from the files, pick the next ready ticket on the goal's path, build it in this session with `/implement`, stop at its PR. Another goal's lanes never stop it ([how](reference/next.md)) |
| `/deliver start [--goal <label>]` | the launch proposal: waves, readiness gaps, **every first-wave question at once**, estimate. One approval, then lanes start |
| `/deliver tick` | one pass: sense, groom, select, dispatch, report. Keep it running with `/loop /deliver tick` |
| `/deliver status` | each goal's progress and lanes, what waits on you, spend, daily CI |
| `/deliver answer <id> <answer>` | answer a parked question; its lane resumes. The director also puts all open questions to you to click: a radio dialog, or one form while lanes run |
| `/deliver pivot` | priorities changed: finish, park or stop lanes; one proposal |
| `/deliver stop` | park everything |
| `/deliver dashboard` | refresh the metrics dashboard |

The director's session does delivery work only. Design, shaping new work, skill or dashboard
changes and open-ended questions are offered to you as separate sessions, so they don't run
on the director's long context or count as its cost.

When that context passes its limit, the director hands over to a fresh session. In the desktop
app the new one moves itself to top level and archives the director it replaces, and asks you
if the app refuses either ([how](reference/state.md#short-sessions)).

UI work is one of these: when a ticket a person will see has no approved design, shaping finds
new screens, a lane parks on something to be drawn, or you ask for UI work, the director offers
a [`/ui-design`](../ui-design/README.md) session ([how](reference/design.md)).

What it relies on:

- `.claude/implement.config.json` (the `/implement` config) and the guard on the repo.
- Your goals, outside the repo in the director's folder (`<root>/goals/`), with a permanent
  id per goal and an append-only history of every change, so what each goal took (lanes,
  tickets, decisions, cost) can be looked up after it is reached ([goals](reference/goals.md)).
  A repo whose goals are still in `.claude/product/goals.yaml` is offered the move, which
  also back-fills the history from git and links the existing ledgers to each goal.
- `.claude/product/autonomy.yaml` ([autonomy, limits and the low-risk checklist](reference/autonomy.md);
  its `principles` and `decide_and_report` cut down what you are asked),
  written with you by `/product-design`'s constitution stage.
- Tickets whose structure it can read: `Part of: #<epic>` / `Depends on: #a, #b | none` lines
  (`/pm` and `/implement prepare` write them), GitHub sub-issues and "blocked by" links;
  `scripts/graph.sh` merges all three and flags tickets that name others only in prose.
- `/harness` slots, when configured, so lanes don't collide.

Rules it never breaks: owner decisions are never defaulted (a lane waits); only your own words
(here, or your GitHub account's comments) count as answers; nothing rated high-risk merges
without you (you merge it, or send it back with `changes: <note>`); goals and decision rights change only with your confirmation.

State lives outside the repo in `~/.claude/implement/<owner>/<name>/deliver/`
([layout](reference/state.md)); `state.json` there is the Now section as data, for Bridge. The dashboard is a private Claude artifact built from
[dashboard/index.html](dashboard/index.html) ([how](reference/dashboard.md)).
