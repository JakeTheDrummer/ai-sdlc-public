# Reference: where designs live and what a design session writes

## Where

Use what the repo already does. Look, in order, at: `.claude/screenshots.config.json`'s
`designs`, the repo's stated docs location (`CLAUDE.md`, `README.md`), and
`docs/design/`. Nothing there → `docs/design/screens/`.

```
docs/design/screens/
  README.md        the index: where designs are reviewed, how the copies are made, each screen
  <Screen>.html    the copy a lane opens: self-contained HTML, or <Screen>.png
```

An existing layout (sources and a build script, per-screen folders) stays as it is; add only
what the index lacks. With no design tool, the HTML copy is the design, reviewed in a
browser.

**The copy must be readable without the design tool.** Lanes run without design connectors,
so what matters to a build (states, wording, behaviour) is also written in the index.

With a `.claude/screenshots.config.json` that has no `designs`, offer to point it at the
index, so `/screenshots` compares against these.

## The index entry

Keep the repo's table if it has one and add the columns it lacks. Each screen needs:

```markdown
### <Screen>
Copy: `<Screen>.html` · Canvas: <link>, artboard <name> · Tickets: #501, #502
Approved <YYYY-MM-DD>          <!-- or: Not approved -->

- States: …
- Wording: …                   <!-- the exact words, where they matter -->
- Behaviour: …                 <!-- what a picture doesn't show -->
```

Long notes go in `<Screen>.md` beside the copy, linked from the entry.

## The ticket's `Design:` line

One line in the issue body (`gh issue edit <n> --body-file`, the rest of the body unchanged).
An existing line keeps its place and list marker (`- Design: …` counts the same):

```
Design: docs/design/screens/Main.html, canvas page "Graph", artboard Main (approved 2026-12-03)
```

| Line | Means (`implement` skill, `reference/ready.md`, R6) |
| --- | --- |
| `Design: <path or link> (approved <date>)` | ready to build from |
| `Design: follows <screen or component>` | a small change in an existing pattern; no session needed |
| `Design: no UI` | nothing a person will see |
| `Design: <path or link> (changed, not approved)` | held until approved again |

Write `(approved <date>)` only after the design is merged and the owner approved it, the date
from `date -u +%F`.

## The status file

`<root>/deliver/design/<topic>.md` (`<topic>` in kebab case; `<root>`:
`run.sh root`). It is the session's memory and all the director reads about the design.
Write it at the start, and after each step.

```markdown
# Design — <topic>

Status: drawing | approved | merged | dropped
Updated: <date -u +%Y-%m-%dT%H:%M:%SZ>
Goal: <id, or none>
Tickets: #501, #502
Screens: docs/design/screens/Main.html
Canvas: <link>
PR: <#n, or none>
Approved: <date> — "<the owner's words>"     <!-- or: no -->
Questions answered: D-502-1                  <!-- or: none -->
New tickets proposed: <title — why>          <!-- or: none -->
Next: <one line>
```

`approved` means the owner said yes and the pull request is still open; `merged` means the
files are on the default branch and the ticket lines are written.

## Answering a parked question

A lane that parked on something to be drawn (`--for D-<n>-<k>`) is answered here, from the
owner's words in this session, **only after the design is merged** (the lane resumes as soon
as its questions are answered):

0. `python <implement>/scripts/questions.py answer <root>/<n>/questions/D-<n>-<k>.json
   "<answer>" --source design` (when the record exists), then `questions.py sync-run <root>/<n>`.
1. In `<root>/<n>/run.md`, under *Product decisions*:
   `D-<n>-<k> → <answer in full words> (see <design path>) (owner, <date>)`.
2. `REPO=<repo> ROLE=director bash <implement>/scripts/run.sh decision <n> <slice> D-<n>-<k> <class> owner answered "<answer>"`
   (`<class>` as asked: `decisions.csv`, or the question in `run.md`).
3. List the id under *Questions answered* in the status file. The director removes it from
   its inbox and resumes the lane at its next tick.

Never answer a `merge_approval`, `plan_approval` or `budget` question here: say it is the
director's (`/deliver answer`).

## Changing an approved design

Set the screen's index entry to `Not approved` and, on each open ticket that points to it,
change `(approved <date>)` to `(changed, not approved)`. If a lane is already building one
of those tickets, say so to the owner: it needs `/deliver` to park it or let it finish on
the old design. Approval then goes as before.
