---
name: pm
description: Use to break a set of gathered product requirements (functional and non-functional, e.g. from a design document) into a parent feature ticket plus a sized, prioritized, dependency-ordered breakdown of child tickets, each with its own acceptance criteria. Typically invoked by /deliver goal when shaping finds requirements no ticket covers, but also works standalone from any requirements doc, approved plan, GitHub issue, or pasted requirements list. Repo-and-product-agnostic — outputs a Markdown ticket breakdown; does not itself create GitHub issues (hand the saved file to /implement prepare --breakdown for that). Not for turning a single already-scoped ticket into a plan (use /implement plan for that).
version: 1.2.0
user-invocable: true
argument-hint: "[path to requirements/design doc, GitHub issue #, or pasted requirements]"
license: Apache 2.0
allowed-tools:
  - Read
  - Glob
  - Grep
  - AskUserQuestion
---

Turns confirmed requirements into a ticket breakdown: one parent feature ticket describing
the whole effort, and a set of child tickets sized, prioritized, and ordered so a team could
pick them up and know what to do first. Pure planning output — this skill never creates
GitHub issues, moves board items, or touches git. That's `/implement`'s job, deliberately
kept separate so `/pm`'s output can be reviewed and revised cheaply before anything becomes
a real ticket.

## Step 1 — load the input

Accept whatever the caller gave you:
- **A file path** (a `/product-design` design doc, or any other requirements doc) — read it.
- **A GitHub issue reference** (`#123`, a URL) — fetch it via the GitHub MCP server if
  connected, else `gh issue view <n> --json title,body`.
- **Pasted requirements** in the invocation itself, or already present in the conversation
  (e.g. `/deliver goal` calling this skill while shaping) — use directly, don't re-ask for
  them.
- **Nothing usable** — ask the user for the requirements or a path to them. Don't invent
  requirements to fill the gap.

Extract, at minimum: a feature name/summary, functional requirements, and non-functional
requirements. If the source has numbered ids (`FR-1`, `NFR-1`, ...), keep them — they make
traceability from ticket back to requirement free. If it doesn't, number them yourself
before breaking down further, so every child ticket can cite exactly which requirement(s) it
satisfies.

If requirements are vague or clearly incomplete for planning (e.g. a one-line feature
request with no acceptance detail at all), say so and ask whether to proceed anyway with
coarser tickets, or pause for clarification — don't silently paper over a thin input with
invented detail.

## Step 2 — check for repo ticketing conventions (optional)

If run inside a repo that has `.claude/implement.config.json`, read it (don't execute
anything from `/implement` itself — just read the config) to learn the board's real
vocabulary:
- `select_fields` — align child tickets' classification to the board's actual field names
  and options instead of inventing your own taxonomy (e.g. if the board has a `Feature` +
  `Aspect` axis, use those instead of a generic "Area").
- Whether the board has a `Size` field and what scale it uses (points, T-shirt, etc.) —
  match it rather than picking your own scale that would need translating later.
- `labels` — if non-empty, consider whether any apply per ticket.

If there's no config, or this isn't a repo at all (planning ahead of any codebase), use
sensible generic defaults (see Step 4) and say you're doing so — the breakdown still works,
it just isn't board-calibrated yet, and `/implement prepare` will ask for missing
classification per-ticket when it actually raises the issues.

## Step 3 — define the parent feature ticket

One ticket representing the whole effort:
- **Title**: the feature name, concise.
- **Summary**: 2-4 sentences — what this delivers and why (pull from the source doc's
  problem/vision section if present).
- **Scope**: a short list of what the child tickets collectively cover, and — if the source
  doc has an "Out of scope" section — what's explicitly excluded.
- This ticket is not meant to be "implemented" directly; it's the umbrella the children roll
  up under, and the natural place for anything genuinely cross-cutting (e.g. "all child
  tickets must pass X non-functional bar").

## Step 4 — break down into child tickets

For each functional requirement (and non-functional requirements that need dedicated work
rather than being a blanket constraint — see below), produce a ticket:

- **Title**: `{Verb} {Noun}` style, action-oriented, matching the repo's naming convention if
  one exists (check recent issue titles via `gh issue list` if unsure and a repo is
  available).
- **Description**: what to build, referencing the requirement id(s) it satisfies (e.g.
  "Implements FR-2, partially FR-4").
- **Size**: a rough estimate. Use the repo's scale if Step 2 found one; otherwise T-shirt
  (XS/S/M/L/XL) with a one-line justification (touches N files/layers, new vs. existing
  pattern, external dependency involved).
- **Priority**: P0 (blocking/must-have for the feature to function at all) through P3
  (nice-to-have, could ship later or be cut). Base this on the source doc, not gut feel — if
  the doc doesn't distinguish, ask the user rather than guessing at what's critical.
  Non-functional requirements are frequently P0/P1 even when they read as "polish" — bear in
  mind the cost of retrofitting things like security or data-migration correctness later.
- **Order**: a sequence number reflecting real dependencies (a ticket that creates a schema
  a later ticket queries must come first) — not just priority order. Note the dependency
  explicitly ("depends on #2 above") when one exists so `/implement` and whoever picks up
  the work can see it without re-deriving it.
- **Acceptance criteria**: a short checklist, testable, specific to this ticket — not a copy
  of the parent's overall requirements. Prefer concrete Given/When/Then or checkbox phrasing
  matching whatever style `/implement prepare` uses in this repo (`- [ ] <criterion>`).

**Non-functional requirements**: don't always need their own ticket. If an NFR is a blanket
constraint on everything (e.g. "all new endpoints must be authenticated"), fold it into the
acceptance criteria of every relevant child ticket instead of creating a ticket nobody can
meaningfully "finish". If an NFR requires standalone work (e.g. "add rate limiting to the
new endpoint", "set up a new metrics dashboard"), give it its own ticket like any functional
one.

**Sizing the breakdown itself**: don't over-fragment. A ticket that's a single small,
cohesive change doesn't need splitting just to hit a smaller size bucket; conversely, don't
bundle unrelated requirements into one oversized ticket just to reduce ticket count. If in
doubt, ask the user which granularity they'd prefer.

## Step 5 — present and iterate

Show the full breakdown as a table (title, size, priority, order, depends-on) followed by
each ticket's full detail (description, requirement ids, acceptance criteria). Ask
explicitly whether the granularity, sizes, priorities, and order match expectations. Revise
in place based on feedback — split, merge, reprioritize, reorder — until the user confirms.

## Output

The confirmed breakdown, in Markdown, structured so `/implement prepare` can turn each
section directly into an issue body without reinterpretation:

```markdown
# <Feature name> — ticket breakdown

## Parent: <Feature name>
<summary, scope, out of scope>

## Tickets

### 1. <Child ticket title>  (Size: M · Priority: P1 · Depends on: none)
Implements: FR-1, FR-3
Part of: #<parent>
Depends on: none

<description>

**Acceptance criteria**
- [ ] <criterion>
- [ ] <criterion>

**Verification**
- <how it is proven: the tests, a hand check, screenshots>

### 2. <Next child ticket title>  (Size: S · Priority: P0 · Depends on: #1)
...
```

**Machine-readable lines.** Every child keeps the two lines `Part of: #<parent>` and
`Depends on: <#k, #m | none>` exactly in that form, on their own lines: `/deliver` reads
them to find ready tickets and the critical path. Before the issues exist they use the
breakdown's own numbers (`#1`, `#2` above); an issue that already exists is written
`#<n> (existing)`. `/implement prepare --breakdown <file>` raises them all in one pass and
replaces the numbers with the real ones (parent first, then children in dependency order).
Give each ticket a **Verification** block (the Definition of Ready needs one) and, for a
change a person will see, the `Design:` line the owner approved.

Return this to the caller (to `/deliver goal`, which saves it beside the goal, or as a
saved file next to the source doc if invoked standalone and a repo/docs location exists) —
this skill's job ends here. Creating GitHub issues from it is `/implement`'s job:
`/implement prepare --breakdown <file>`, one approval for the whole set.
