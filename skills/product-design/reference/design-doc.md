# Stage 7: design document

**Goal:** synthesize stages 1–6 into a short, durable document the user can approve, and
that `/deliver goal` (stage 8, through `/pm`) and any later reader can work from without reconstructing the
conversation.

## Where it lives

- If the working tree is a git repo: save under `docs/design/` (create the folder if it
  doesn't exist) as `YYYY-MM-DD-<kebab-case-feature-name>.md`. If the repo has its own
  documentation convention (check `CLAUDE.md` / `README.md` for a stated docs location),
  use that instead — don't invent a second convention next to an existing one.
- If there's no repo (greenfield, no code yet): save to the session scratchpad and offer to
  send it to the user as a file (`SendUserFile`) once approved.

Keep it out of the way of application code — this is a planning artifact, not shippable
output.

## Template

```markdown
# <Feature name>

Status: Draft
Date: <YYYY-MM-DD>
Grounded on: <branch/commit, or "no existing code">

## Problem & vision

<2-4 sentences from stage 2 — what problem this solves, for whom, why now.>

## Approach

<A few paragraphs describing the settled feature shape from stage 3, and the mockup from
stage 4 if one exists — link/embed it.>

## Requirements

### Functional
- FR-1: <requirement>
- FR-2: <requirement>

### Non-functional
- NFR-1: <requirement>

(Carry the exact ids and wording confirmed in stage 5 — do not silently reword here.)

## Architecture & changes

<What parts of the system this touches, at a level useful to an implementer: new/changed
domain concepts, new endpoints or workflows, data model changes, external
services/integrations. Reference real file/module paths found during stages 1 and 6 where
possible — a vague "touches the backend" is not useful to whoever picks this up.>

## Risks & open questions

<Findings from stage 6 that were accepted rather than resolved, plus anything still
genuinely undecided. If empty, say "None identified" rather than omitting the section.>

## Out of scope

<What this explicitly does NOT cover, if that boundary came up in conversation — prevents
scope creep during ticketing/implementation.>
```

## Review loop

1. Draft the document, then show it to the user (in full, or as a rendered file — whichever
   fits the client) rather than just describing it.
2. Ask explicitly for approval or changes. Treat feedback on *substance* (missing
   requirement, wrong architecture call, scope disagreement) as a loop back to whichever
   earlier stage actually owns that content — don't just patch the doc and move on if the
   substance changed. Feedback on *wording/structure* can be applied directly here.
3. Only once the user approves does this stage count as done. Mark the doc's `Status:` as
   `Approved` at that point.

## Handing forward

Stage 8 (`/deliver goal --from <doc>`) needs: the approved document (path or content) and the numbered requirements
it contains. Nothing else from earlier stages needs to be re-passed — the doc is the single
source of truth from here on.
