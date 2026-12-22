# Reference: Definition of Ready

A ticket is **ready** when an agent could plan it without guessing. `prepare` checks it
before raising an issue; `/deliver` checks it when grooming and only dispatches ready
tickets; `plan` reads it when the issue came from elsewhere.

| # | Check | How to tell |
| --- | --- | --- |
| R1 | Acceptance criteria | at least one testable `- [ ]` criterion under "Acceptance criteria" |
| R2 | Verification | a "Verification" section saying how it will be proven |
| R3 | Size | a Size on the board or in the body (any scale the repo uses) |
| R4 | Dependencies | stated as below (`Depends on: none` counts); every issue named exists |
| R5 | Parent | stated as below when the ticket belongs to an epic |
| R6 | Design | when a person will see the change, a `Design:` line naming an approved design (`(approved <date>)`) or `follows <existing screen or component>`; otherwise "no UI" ("Design, below") |
| R7 | No open owner decision | nothing in the body marked TBD/open/"ask", and no question in its `run.md` waiting for the owner |

## Design (R6)

The `Design:` line may stand alone or be a list item.

| The ticket says | R6 |
| --- | --- |
| `Design: <path or link> (approved <date>)` | met |
| `Design: follows <screen or component>` | met: a small change in an existing pattern |
| `Design: no UI` | met |
| `Design: <path or link>`, no approval mark (older tickets, designs made elsewhere) | **ask the owner once**, all such tickets together: do these stand as approved? Yes → add `(approved <date>)` to each line; no → not met |
| `Design: … (changed, not approved)`, or nothing, on a change a person will see | not met: the design is drawn and approved first (the `ui-design` skill) |

Only the owner approves a design or says a change follows a pattern: an agent may propose
the line, never write it unasked. Designs and their index: the `ui-design` skill's
`reference/files.md`.

## How structure is read (every skill uses this one rule)

| | Counts when the issue has… |
| --- | --- |
| **Parent / epic's children** | a `Part of: #<n>` line, **or** is a GitHub sub-issue of #<n> |
| **Dependencies** | a `Depends on: #a, #b` line (every `#number` on it), **or** GitHub "blocked by" links |

The deliver skill's `scripts/graph.sh` implements it, and other scripts call it rather than
reading issues themselves (the devlog's `gather.py`); `usage.py` records `parent` the same way.
A ticket that names other issues only in prose has no structure yet: offer to add the links.

## Report

One line per ticket: `#<n> ready` or `#<n> not ready: R1, R6 — <what is missing>`.

- `prepare`: a missing item is asked of the user before the issue is raised (R1, R2 are
  already required there).
- `/deliver`: a ticket that is not ready is never dispatched. Missing items the agent can
  fill from files (R4 `none` when the breakdown says so, R5 from the parent's task list) are
  filled and noted; anything else goes to the owner in the next inbox round. A ticket that
  needs a design is offered a design session (the `deliver` skill's `reference/design.md`).
