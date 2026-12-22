# Shaping a goal with the owner (`/deliver goal`)

The owner says what they want in their own words ("I want people to upload a receipt, have
it read automatically, and then split the expense with their team or one colleague"). The director turns
that into goals the delivery loop can run, **grounded in tickets**: every goal is a set of
epics and issues that together deliver what the owner asked for, and the owner confirms that
set before anything is dispatched.

Shaping runs in a session of its own, not in a running director's (`SKILL.md`, "Delivery
work only"): that director picks up the goals from their file, so step 6's `/deliver start`
is offered only when none is running.

This is a conversation, not a report. The owner should feel they are working it out with a
colleague who has done the homework.

## Where it starts

- **The owner's words** (the usual case): step 1 numbers them.
- **A design document** (`--from <path>`, usually from `/product-design`): its numbered
  requirements (`FR-1`, `NFR-1`, …) are the requirements, ids kept; its out-of-scope list is
  out. Step 1 plays back the doc's problem in one line and proposes the split into goals; step
  2 asks only what the doc leaves open.
- **Something new that needs exploring first** (no code or design for it yet, and the
  questions that would shape it are about the product rather than scope): offer
  `/product-design` as a session of its own, which ends by coming back here with `--from`.
  Never run its discovery inside shaping.

## How each turn reads

- **Lead with the one thing that needs them**, usually a question with a recommendation.
  Put the reasoning after it, briefly.
- **Short.** About eight lines of prose per turn, plus at most one short list or table.
  Research happens between turns (read issues, run `graph.sh`, search); report its
  conclusions, never its process.
- **Show, don't describe,** when a decision turns on how things fit together (which epic a
  requirement lands in, what a dependency chain pulls in, what a screen does today), and on
  every round when the repo's `explainer` is `always`: give the round an explainer page
  (`/implement`'s `reference/questions.md`, "The explainer page"), from a list file in
  `<root>/deliver/explain/`, published and linked before the dialog.
- **A few decisions at a time**, each with options and a recommended one
  (`/implement`'s `reference/questions.md` format, pros and cons per option; the radio
  dialog for one to four, a form for more; never options as prose to answer by typing).
- **Their words, then yours.** Play back what they asked for before proposing anything, and
  keep their words for the goal's outcome.
- Never answer a product question for them, and never drop part of what they asked for
  without saying so and getting their agreement.

## The steps

Each step ends with the owner's answer; the next step starts from it. Keep a scratch record of
the shaping in `<root>/deliver/shaping-<date>.md` (requirements, answers, ticket map) so a
fresh session can resume it.

1. **Play it back and split it.** One line restating the outcome. Then number the
   requirements in it (R1, R2…, in their words), and propose an ordered split into goals,
   titles only, each "a person can…". Ask: is that the outcome, and the order?
   *Example:* "R1 upload a receipt · R2 have it read automatically · R3 split it with one
   colleague · R4 split it across a team. I'd make three goals: upload and reading (R1, R2),
   splitting with a colleague (R3), team splits (R4). Does that order match what matters
   most?"
2. **Settle what shapes the scope**, only the questions whose answers change which tickets
   are in: what counts as done for each requirement, what is in or out (one colleague before
   a team? is reading automatic only, or can people correct it?). Use what the repo already decided
   (decision log, `run.md`s, issue comments) and say where it came from.
3. **Map the words to tickets.** For each requirement, find the epics and issues that
   deliver it: search the repo's issues, **open and closed** (titles, bodies, labels, the
   board, the epics' task lists and sub-issues), read the epics' children
   (`graph.sh --epic`) and their dependencies. A closed issue that delivered a requirement
   counts as covered (state `done`). An existing epic is used even when it is broader than the
   goal; `min_scope` trims what the goal schedules from it. Present one compact table per goal:

   | Requirement | Covered by | State |
   | --- | --- | --- |
   | R1 upload a receipt | #40 (epic) → #41, #42 | open, ready |
   | R2 read it automatically | #43 | open, blocked by #38 |
   | R4 split across a team | **none** | gap |

   Then the three things the owner must see:
   - **Gaps:** a requirement no ticket covers.
   - **Extra:** tickets the chain pulls in that the requirement doesn't need (offer to cut
     them with `min_scope`).
   - **Conflicts:** a dependency that contradicts a recorded decision or the requirement (a
     chain to the live payment provider when the owner chose its sandbox). Ask: change the ticket, or
     ignore that link for this goal (`ignore_dependencies`, with the reason)?
4. **Close the gaps.** A gap is a requirement that no issue, open or closed, covers after a
   second search in the requirement's own words and its synonyms. Before drafting, show the
   closest existing tickets for it and ask whether one of them covers it (amend that one if
   it nearly does). Only then draft the missing ticket(s) with `/pm` (from the requirements, or
   the design doc), **under an existing epic** for that area: `/pm`'s parent is that epic. A
   new epic is raised only when no existing epic fits, and then the goal's existing issues
   are linked under it (`Part of:` line or sub-issue), never re-raised. Save the breakdown as
   `<root>/deliver/breakdown-<goal>-<date>.md`, show it, and on the owner's yes raise it in one
   pass: `/implement prepare --breakdown <file>` (`--parent <epic>` when it files under one). A requirement may go without a ticket **only when
   the owner says so explicitly**: record it under the goal's `untracked` with their reason.
5. **Confirm the set.** One last table per goal: requirement → tickets, all covered. Ask the
   owner to confirm that **this set of functionality is what they asked for**. Their yes is
   the coverage sign-off; nothing is dispatched for a goal without it. Where the set has new
   screens or flows with no approved design, name those tickets and offer a design session
   for them (`reference/design.md`); `done_when` doesn't wait for it, dispatching does.
6. **Done when, then write.** Propose `done_when` (the tickets that must close, and any check
   command the repo already has for this behaviour), show the YAML for the goal(s), and write
   them into the goals file (`goals.py where --repo <repo>`; normally `<root>/goals/goals.yaml`) on the owner's yes, in the order they chose, each with
   a new label (G<n>, never one used before: `<root>/goals/ids.tsv` lists them) and no
   `uid`. Then `python <skill>/scripts/goals.py sync --repo <repo> --source shaping`, which
   gives each its permanent `uid` and records it. No pull request. Then offer `/deliver start`.

## Grounding rules

- **Tickets carry the work.** Every requirement maps to at least one open or closed issue;
  every goal names its epics. The director never plans, dispatches or reports work that has
  no ticket.
- **Existing tickets first, never re-created.** Existing epics and issues, open or closed,
  are the goal's tickets. Reuse them and, where needed, amend them (a missing acceptance
  criterion, a `Part of:` line, a dependency link) rather than raising a new one. Never raise
  an issue or epic that duplicates an existing one; when unsure whether two are the same,
  ask the owner. Amending an issue is shown to the owner like any other change.
- **Missing structure is fixed, not worked around.** A ticket that belongs to the goal but
  has no `Part of:` line or sub-issue link, or states its dependencies only in prose, gets the
  link added (on the owner's yes, in one batch), so later runs read the graph instead of
  re-deriving it.
- **Coverage is the owner's to sign off.** Only their explicit confirmation in step 5 marks a
  goal as covered (`coverage_confirmed: <date>`).
