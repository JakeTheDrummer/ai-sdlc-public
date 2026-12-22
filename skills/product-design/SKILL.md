---
name: product-design
description: Use for product design and feature-refinement sessions — taking a rough idea or a named area of an application from vague to an approved design document. Optionally reviews the current codebase for background, gathers product vision from the user, iterates on feature ideas through conversation, optionally produces a Figma or Claude Design mockup, gathers numbered functional and non-functional requirements, has an agent sanity-check them against the real codebase and flag downstream effects, and writes a short design document; also writes the product's constitution (the standing rules /deliver and lanes read). It then hands the document to /deliver goal --from <doc>, which maps the requirements to tickets, drafts the missing ones with /pm and raises them. Repo-and-product-agnostic: works in any codebase, any tech stack, or with no existing code at all. Not for turning wanted outcomes into goals and tickets when no design exploration is needed (use /deliver goal), for a bug or feature that already has a clear, agreed spec (use /implement directly), for screens (/ui-design) or critiquing an existing screen's visual design (use /impeccable).
version: 1.3.3
user-invocable: true
argument-hint: "[feature idea or area to explore] [--from <branch>]"
license: Apache 2.0
allowed-tools:
  - Bash(git *)
  - Read
  - Glob
  - Grep
  - Agent
  - AskUserQuestion
  - Skill
---

Runs a structured product-design conversation from a rough idea (or a named area to
improve) through to an approved design document, then hands it to `/deliver goal`, the one
place where wanted outcomes become goals and tickets. Seven stages, each a soft gate — move to the next only once the current one feels
settled, and loop back a stage when new information changes the picture (this is explicitly
expected, not a failure mode: see "Loops" below).

This skill holds no product, repo, or ticket-tool opinions of its own. It is deliberately
generic — a Rails app, a game, a CLI, a mobile app, a brand-new greenfield idea with no
code yet, all go through the same stages. Tickets, boards and goals are not its business:
it never raises an issue. `/deliver goal --from <doc>` does that, through `/pm` and
`/implement prepare --breakdown`.

## Stage overview

| # | Stage | Reference | Kind |
|---|---|---|---|
| 0b | Constitution: goals, decision rights | `reference/constitution.md` | Conversation, once per product |
| 1 | Background code/feature review | `reference/discovery.md` | Optional agent |
| 2 | Gather product vision | `reference/discovery.md` | Conversation |
| 3 | Iterate & suggest features | `reference/discovery.md` | Conversation loop |
| 4 | Mockup (Figma / Claude Design) | `reference/mockup.md` | Optional agent |
| 5 | Gather requirements | `reference/requirements-review.md` | Conversation |
| 6 | Feasibility & downstream-effects review | `reference/requirements-review.md` | Agent, may loop to 2 |
| 7 | Write design document | `reference/design-doc.md` | Synthesis |
| 8 | Hand off to `/deliver goal --from <doc>` | `reference/handoff.md` | Skill or session |

## Step 0 — establish the starting point

Before anything else, work out **where in the codebase this design is grounded**:

1. If the invocation names a specific area/feature (e.g. `/product-design invoice export`),
   that's the topic — but you still need a *branch*.
2. Check `git status` / `git branch --show-current`. If the working tree is clean and on the
   repo's main branch, that's the default grounding point.
3. If the user passed `--from <branch>`, or the working tree is on a feature branch with
   relevant in-progress work, or it's simply unclear which point to design from — **ask**.
   Never silently assume a branch that isn't the checked-out one; never silently ignore an
   in-progress branch that looks relevant to the topic.
4. If this isn't a git repository at all (a from-scratch product idea, no code yet), skip
   grounding entirely and say so — stage 1 becomes "no existing code to review" and stage 6
   becomes "no downstream effects to check", both noted explicitly rather than silently
   skipped.

Record the grounding point (branch/commit, or "no code") — every later stage refers back to it.

## Stage 0b — constitution (once per product)

See `reference/constitution.md`. If the repo has no `.claude/product/` yet, ask whether to
set up the product's standing rules (`autonomy.yaml`) and first goals that `/deliver` and
`/implement --lane` read; skip on "no". If they exist, Stage 7 proposes any change the design
makes to them, with the design doc.

## Stage 1 — background review (optional agent)

See `reference/discovery.md`. Skip only if the user explicitly says they don't need it (e.g.
they already know the code and want to move straight to vision) or there's no code to review.
Otherwise spawn a research agent to summarize the current state of the relevant area before
you talk product with the user — arriving at stage 2 with real context beats arriving blank.

## Stage 2 — gather product vision

See `reference/discovery.md`. If the invocation already states the vision in enough depth to
work with, don't re-ask it — summarize your understanding back and confirm. Otherwise ask,
grounded in stage 1's findings where available.

## Stage 3 — iterate and suggest features

See `reference/discovery.md`. A conversational loop: propose directions shaped by the area
the user named and stage 1/2's findings, get reactions, narrow or branch, repeat until the
feature shape feels settled. Run this for as long as it takes — do not truncate exploration
to hit a fixed number of rounds.

## Stage 4 — mockup (optional agent)

See `reference/mockup.md`. Only when a visual "this is what it could look like" artifact
would materially help the conversation (new or changed UI, a layout question, a flow the
user is struggling to picture). Skip for backend-only, API-only, or infra-only features —
ask if unsure rather than assuming.

## Stage 5 — gather requirements

See `reference/requirements-review.md`. Turn the settled feature shape into an explicit list
of functional and non-functional requirements. Read them back to the user and get confirmation
that the list matches their expectations — this is the contract the rest of the flow builds on.

## Stage 6 — feasibility & downstream-effects review (agent)

See `reference/requirements-review.md`. Spawn an agent to check the requirements against the
real codebase (or, if stage 1 already covered the relevant ground thoroughly, extend that
agent's findings rather than re-running from scratch) and flag anything that changes the
picture: a requirement that conflicts with existing architecture, a downstream system that
would break, missing groundwork. **If real conflicts surface, loop back to stage 2** — the
requirements need to change, not just get a footnote. Log the loop briefly to the user so the
history stays legible.

## Stage 7 — design document

See `reference/design-doc.md`. Once stage 6 comes back clean (or the user accepts noted
risks), synthesize everything into a small design document — problem, approach, requirements,
architecture/changes, risks, open questions. Save it to the repo (or the scratchpad if there's
no repo) and show it to the user for approval before moving on.

## Stage 8 — hand off to `/deliver goal`

See `reference/handoff.md`. With the design doc approved, offer to turn it into goals and
tickets: `/deliver goal --from <design doc path>`, here on the owner's yes or as a session of
its own. Shaping there maps each requirement to existing tickets, drafts only the missing ones
with `/pm`, raises them in one approval (`/implement prepare --breakdown`) and gets the
owner's sign-off on coverage. On "not now", the design doc is the deliverable. Building any
ticket is later work (`/deliver next`, `/deliver start` or `/implement #<issue>`): say so.

## Loops

This flow is not strictly linear. Expect and support looping back:
- Stage 6 finds a conflict → back to stage 2 (vision needs revisiting), then re-walk 3–6.
- Stage 5 requirements review surfaces a gap → back to stage 3 to explore the missing angle.
- The user rejects the stage 7 doc on substance (not just wording) → back to whichever stage
  the substance issue actually belongs to.

Each time you loop, say explicitly which stage you're returning to and why — don't just
silently re-ask questions, or the user loses the thread of why the conversation moved.

## Gates & safety

- **Show the hard choices.** A choice in vision, requirements or feasibility that four lines
  can't explain gets an explainer page with diagrams, screenshots and code (`implement`
  skill's `reference/questions.md`, "The explainer page"), from a list file of the round,
  published before the round is asked; with the repo's `explainer: always`, every round.
- **Ask, don't assume**, at every stage transition — a short "does this look right before I
  move on?" beats guessing and re-doing the stage later.
- Agents in stages 1, 4, and 6 are read-only/advisory — they research, screenshot, or mock up;
  they never modify the working tree. Nothing in this skill commits code.
- This skill never raises issues or writes goals; Stage 8 hands the doc to `/deliver goal`
  on the user's yes. If `/deliver` isn't installed, say so and leave the design doc as the
  deliverable.
