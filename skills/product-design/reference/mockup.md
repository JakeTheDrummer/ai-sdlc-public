# Stage 4: mockup (optional agent)

**Goal:** give the user a concrete "this is what it could look like" artifact when a visual
would meaningfully sharpen the conversation — never as a default step.

## When to run this stage

Run it when any of:
- The feature involves new or materially changed UI (a new screen, a new flow, a
  reorganized layout).
- The user is struggling to describe what they want in words ("something like... I'm not
  sure, maybe a panel?").
- The user explicitly asks for a mockup, wireframe, or visual.

Skip it (say so, don't just silently omit) when:
- The feature is backend-only, API-only, data-model-only, or infra-only.
- The UI change is trivial/obvious enough that a mockup adds ceremony, not clarity (e.g.
  "add a new field to an existing form" in a codebase with a clear form pattern).

If unsure, ask the user rather than assuming either way.

## How to run it

Two available paths — pick based on what's available and what the user prefers; ask if both
apply and it's not obvious:

### Path A — Figma

Use when the user has a Figma workflow (an existing file, a design system in Figma, a
stated preference) and the Figma MCP tools are connected.

1. Load the `figma-generate-design` skill (via `Skill`) — it is the mandatory entry point
   for translating an app page/flow into Figma from code or description, and it in turn
   loads `figma-use` as needed. Do not call `use_figma` or `create_new_file` directly.
2. Ground the mockup in the current app: if stage 1 found existing screens/components,
   reference them (via Code Connect / library search per that skill) rather than inventing
   a disconnected new style.
3. Bring back a link or screenshot for the user to react to. Treat their reaction as more
   design-iteration fuel for stage 3/5, not a final artifact to rubber-stamp.

### Path B — Claude Design (artifact-based mockup)

Use when there's no Figma workflow, or a fast in-conversation visual is enough.

1. Use the `design` skill to draft a multi-artboard visual design published as an Artifact
   (UI mockups/screen flows are an explicitly supported case). Follow that skill's own
   process for drafting and publishing.
2. Share the artifact link with the user and treat their reaction as design-iteration input.

## Agent delegation

Either path can be delegated to a subagent if the mockup work is substantial (multiple
screens, a full flow) and you want to keep the main conversation free to keep iterating on
requirements in parallel. If you delegate:
- Give the agent the settled feature shape from stage 3, the stage 1 background summary,
  and explicit instruction on which path (Figma vs Claude Design) to use.
- Make clear it should produce something to react to, not a finished/approved design —
  this is still an exploration tool at this point in the flow.
- Run in the background only if the conversation has other useful work to do while it
  runs; otherwise foreground is simpler and avoids stalling stage 5 on nothing.

## Mockup or approved design

This stage's mockup is for thinking with; nothing is built from it. A design to build from is
drawn, approved by the user and recorded on the tickets with the `ui-design` skill, in a
session of its own once the tickets exist (after `/deliver goal` raises them). Say so when the feature has new or
changed screens, and keep the mockup's link in the design document so that session starts
from it.

## After the mockup

Fold the user's reaction back into the running feature shape before moving to stage 5. A
mockup that changes the shape materially may justify one more turn of stage 3 before
requirements are written down.
