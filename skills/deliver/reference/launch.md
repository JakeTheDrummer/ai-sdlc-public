# `/deliver start` — the launch proposal

**Goal:** one message the owner approves once, after which lanes run without them except for
what parks. The path is shortest when every question the first wave will raise is asked
**now**, not as lanes reach it.

## Steps

1. **The goal.** `start --goal <label>`, else the first `active` goal the director does not
   deliver yet (`goals.py active`; the Now goals, `reference/state.md`). Goals already
   delivered keep their lanes: a launch adds this goal beside them, never in their place. A
   goal that `/deliver next` sessions pick moves to the director only on the owner's yes. Not grounded (a requirement with
   no ticket or owner waiver, or no `coverage_confirmed`) → shape it first
   (`reference/shaping.md`, from step 3). None, or no `done_when` → ask for
   one (`/deliver goal`), stop.
2. **The graph.** `REPO=<repo> bash <skill>/scripts/graph.sh --epic <e> [--epic …]` (with
   `--ignore <issue>:<on>` for each of the goal's `ignore_dependencies`) for the
   goal's epics. With `min_scope: true`, keep only tickets a `done_when` check names (an
   issue) or that a kept ticket depends on, transitively; list the rest as cut.
3. **Readiness.** Each kept open ticket against `<implement>/reference/ready.md`. Fill what
   the files settle (R4/R5) and say so; the rest becomes a question in this proposal. A ticket
   missing entirely (a dependency named in prose, a `done_when` check no ticket covers) →
   draft it with `/pm` and propose raising it (`/implement prepare`). Tickets held for a
   design (R6) go in the proposal as one design offer per set of screens
   (`reference/design.md`).
4. **Waves.** Wave 1 = ready tickets, longest `tail` first, at most the room and the slots
   this goal may use (`state.py plan --slots <slots> --wip <lanes> --ready <label>=<n>`:
   `lanes` (both from `machine.py show`) holds across every goal's running lanes, and a goal pinned to slots runs only
   there); later waves follow dependencies. A ticket already in another goal's lane is left out. Two tickets whose likely files overlap (same
   area or module in their bodies) go in different waves.
5. **Questions up front.** For each wave-1 ticket, spawn its planner now, in parallel, as
   `/implement` would (`<implement>/reference/agents.md` §2, `Task: plan`), after
   `run.sh issue <n>` has seeded the run and the issue body is in `run.md`. Collect every
   `QUESTIONS` and brief **Product decisions** not settled by the issue, and run the
   `implement-gatekeeper` on each brief that came back. Write each item as a question
   record (`<implement>/reference/questions.md`, "The record"), then record it with
   `ROLE=director run.sh decision … owner asked`. Tickets with no questions keep their brief; their lanes
   start from it.
6. **Estimate.** From the ledger (`<root>/usage.csv`): median `total_cost` and `wall_min` per
   slice (by Size where there are five or more of that size) × tickets, and the waves'
   critical path. Say it is an estimate.
7. **The proposal** (save it as `<root>/deliver/launch-<label>-<date>.md`; show a summary):
   - goal and `done_when`; tickets in scope, cut by min-scope;
   - waves with lanes, each wave-1 lane's model and why (`reference/dispatch.md`, "The
     lane's model"; the owner may change any), and the critical path;
   - not-ready tickets and the fixes made or proposed; tickets to raise;
   - **every question**, numbered, in `/implement`'s `reference/questions.md` format, each
     saying which ticket and lane it holds (each a question record, put to the owner as
     `reference/questions.md` in `implement` says: the radio dialog for 1–4, one form for more); what principles and `decide_and_report` settled,
     one line each, for information;
   - estimate (cost, elapsed time), budget, and auto-merge state.

   After saving it: `python <skill>/scripts/state.py now --repo <repo> --launch proposed --proposal launch-<label>-<date>.md`.
8. **Approval.** Record the answers in each ticket's `run.md` (*Product decisions*) and
   `run.sh decision … owner answered`; raise approved new tickets. Write `state.md` (Now and
   Log with `scripts/state.py now --add-goal <label> --by director --launch approved --dispatching on
   --auto-merge on|off --log "launch approved"`, Waves by hand: `reference/state.md`), then dispatch wave 1 (`reference/dispatch.md`) and tell the owner how to keep
   it going: `/loop /deliver tick` in this session (or a scheduled run), `/deliver status`
   any time.

A question the owner leaves unanswered parks only the tickets it holds; the rest launch.
