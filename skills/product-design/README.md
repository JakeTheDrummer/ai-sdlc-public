# `/product-design` — rough idea → ticket-ready spec

A Claude Code skill that runs a structured product-design conversation: from a vague idea
or a named area of an application, through background research, vision, iterative feature
exploration, an optional mockup, confirmed requirements, a feasibility check against the
real codebase and a short design document, which it hands to `/deliver goal` to become
goals and tickets.

Repo-and-product-agnostic on purpose: it holds no board, tech-stack, or ticket-tool opinions
of its own. It works in any codebase (or none at all, for greenfield ideas), and only
touches repo-specific conventions at the very end, through `/implement`'s own
`.claude/implement.config.json`.

## Usage

```
/product-design                              # open-ended; asks for the area/topic
/product-design invoice export flow           # named area to explore
/product-design --from feature/voice-tts      # ground research on a specific branch
```

## The stages

1. **Background review** (optional agent) — summarizes the current state of the relevant
   code/feature area before talking product.
2. **Gather vision** — problem, audience, success criteria, constraints.
3. **Iterate & suggest features** — a genuine back-and-forth loop until the shape settles.
4. **Mockup** (optional agent) — Figma or Claude Design, only when a visual would help. A design
   to build from comes later, from [`/ui-design`](../ui-design/README.md).
5. **Gather requirements** — explicit, numbered functional + non-functional list, confirmed
   with the user.
6. **Feasibility & downstream-effects review** (agent) — checks requirements against the
   real codebase; loops back to stage 2 on a genuine conflict.
7. **Design document** — problem, approach, requirements, architecture/changes, risks, open
   questions. Saved to `docs/design/` (or the repo's own docs convention).
8. **Hand off to `/deliver goal --from <doc>`** — only on explicit go-ahead: shaping maps the
   requirements to existing tickets, drafts the missing ones with `/pm`, raises them in one
   approval (`/implement prepare --breakdown`) and records the goal.

Stages are soft gates, not a strict pipeline — the flow is designed to loop back (e.g. stage
6 finds a conflict → back to stage 2) rather than barrel forward with a stale answer.

## What it produces

- A design document (Markdown, saved in-repo or handed to you as a file).
- The product's constitution (`.claude/product/autonomy.yaml`), once per product.

Goals and tickets come from `/deliver goal --from <doc>` (stage 8). Building them is later:
`/deliver next`, `/deliver start` or `/implement #<issue>`.

## Requirements

- None strictly required to run stages 1–7 (works with just conversation + code reading).
- `/deliver` (with `/pm` and `/implement`, and `.claude/implement.config.json` in the target
  repo) for stage 8.
- Figma MCP tools connected, or none (Claude Design artifacts work without extra setup), for
  stage 4.

## Layout

```
product-design/
├── SKILL.md                        # router: stages, gates, loop rules
├── README.md                       # this file
└── reference/
    ├── discovery.md                # stages 1-3: background review, vision, iteration
    ├── mockup.md                   # stage 4: Figma / Claude Design
    ├── requirements-review.md      # stages 5-6: requirements + feasibility agent
    ├── design-doc.md               # stage 7: template + review loop
    └── handoff.md                  # stage 8: hand-off to /deliver goal
```
