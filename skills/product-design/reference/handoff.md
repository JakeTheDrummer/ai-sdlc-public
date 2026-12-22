# Stage 8: hand off to `/deliver goal`

**Goal:** the approved design document becomes goals and tickets in the one place that does
that, `/deliver goal`, so tickets are never raised twice or outside a goal.

1. Ask plainly whether to turn the design into goals and tickets now. Earlier enthusiasm is
   not consent: this is the first step with visible side effects (issues on the board).
2. **Yes** → `/deliver goal --from <design doc path>` (the `deliver` skill's
   `reference/shaping.md`, "From a design document"). It needs the repo's
   `.claude/implement.config.json`; if missing, say so and offer `/implement`'s scaffold. Run
   it here when this session is short, else offer it as a session of its own with that
   prompt. Shaping reuses existing epics and issues, drafts the missing tickets with `/pm`,
   raises them with `/implement prepare --breakdown` on one approval, and records the goal.
3. **No / not now** → stop. The design doc (Stage 7) is the deliverable; make sure the user
   has its path. A `/pm` breakdown can still be drafted from it standalone if they ask.
4. Either way, say where building happens: `/deliver next` (one ticket at a time),
   `/deliver start` (parallel lanes) or `/implement #<issue>`, each started separately.
