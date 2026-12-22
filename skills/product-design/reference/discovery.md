# Stages 1–3: background review, vision, iteration

## Stage 1 — background review (optional agent)

**Goal:** arrive at stage 2 already knowing what the application currently does in the
relevant area, so the vision conversation builds on reality instead of guesses.

1. Determine scope: the named area/feature if the user gave one, otherwise the whole
   product at a high level.
2. Spawn a research agent (`subagent_type: Explore` for a narrow, code-only look; plain
   `Agent`/general-purpose if it should also read docs, READMEs, or architecture files) with
   a self-contained prompt covering:
   - The grounding point established in Step 0 (branch/commit, or "no code").
   - What to look for: existing features in/near the named area, how they're structured,
     relevant domain models, any existing docs (README, ARCHITECTURE.md, CLAUDE.md) that
     describe intent, and any TODOs/known gaps mentioned in code comments or issues.
   - What NOT to do: no edits, no opinions on what to build next — this is pure background,
     stage 3 is where suggestions happen.
   - A summary of manageable length (a "brief a colleague joining this conversation cold"
     framing works well) rather than a full file dump.
3. Run this in the **foreground** if stage 2 depends immediately on the result (usual case);
   background only if the user wants to keep talking about scope while it runs.
4. Present the summary to the user briefly before moving to stage 2 — they may correct or
   add context the agent couldn't see (recent decisions, non-code constraints).

Skip this stage only when: the user explicitly says to skip it, the topic is genuinely
greenfield with nothing to review, or the user has already given you enough of a technical
summary in the invocation itself.

## Stage 2 — gather product vision

**Goal:** a clear statement, in the user's own words, of what they're trying to achieve and
why — not yet *how*.

If the original invocation already answers the questions below in enough depth, skip asking
and instead summarize your understanding back for a quick confirmation.

Otherwise, ask (batch these — don't interrogate one at a time):
- What problem or opportunity is this about? Who is it for?
- What does success look like — a metric, a user outcome, a qualitative bar?
- Any constraints already known: timeline, must-integrate-with-X, must-not-break-Y,
  platform/tech constraints?
- Is there a rough shape already in mind, or is this genuinely open?

Use `AskUserQuestion` when the question set is short and has a natural small set of
answers (e.g. "which of these three directions feels closest?"); use plain conversation
for open-ended framing questions that don't reduce to options.

Write the settled vision back in 2–4 sentences before moving on, so both sides are working
from the same statement for the rest of the session.

## Stage 3 — iterate and suggest features

**Goal:** turn the vision into a settled, concrete feature shape through genuine
back-and-forth — not a single list dropped on the user.

Loop:
1. Propose 2–4 concrete directions or features, grounded in stage 1's findings (reuse
   existing patterns/components where sensible; flag where a direction would cut against
   the current architecture) and shaped by stage 2's vision. Keep each direction to a few
   sentences — enough to react to, not a spec yet.
2. Get the user's reaction: which lands, which doesn't, what's missing, what should combine.
3. Narrow, branch, or go deeper based on that reaction. If the user wants to explore a
   tangent, follow it — this stage exists precisely to let the shape move.
4. Repeat until the user converges on a shape they're happy to formalize into requirements.
   There's no fixed round count — some sessions settle in one pass, others take many. Don't
   truncate exploration to "finish the stage"; truncating here produces a spec for the wrong
   feature.

Signs it's time to move to stage 4/5: the user is talking about specifics (fields, flows,
edge cases) rather than direction, or they say something like "yes, that one" without
qualification.
