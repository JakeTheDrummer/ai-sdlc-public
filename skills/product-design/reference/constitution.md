# Stage 0b — constitution (the product's standing rules)

**Goal:** the files every delivery agent reads before deciding anything, written once per
product with the owner and updated when a design session changes them. The standing rules
live in the repo under `.claude/product/`; the goals live outside it, in the director's
folder, because they change with the owner's focus, not with the code.

| File | What it says | Schema |
| --- | --- | --- |
| the goals (`<root>/goals/goals.yaml`, outside the repo) | ordered outcomes, their "done when" checks and epics; written by `/deliver goal`, not here | the `deliver` skill's `reference/goals.md` |
| `autonomy.yaml` | what agents decide alone, what comes to the owner, when a change may auto-merge | the `deliver` skill's `reference/autonomy.md` |
| links | where the design system, standards (`.claude/standards.config.json`) and architecture decisions (ADRs) live | listed at the top of `autonomy.yaml` as comments |

`<deliver>` is the `deliver` skill's directory: a sibling of this skill's directory
(`<this skill>/../deliver`), as installed by ai-sdlc. If it is missing, say so and use the
shapes shown in this file's examples only after the owner confirms them.

## When to run it

- **No `.claude/product/autonomy.yaml` yet** (a new product, or a repo adopting agentic delivery): run it
  after Step 0 and before Stage 1. Ask whether to; it is skippable for a one-off design.
- **It exists**: at Stage 7 (design doc), check whether the design needs a new autonomy rule (a new high-risk path, a new decision class). Propose the
  edit with the design doc; never edit silently.

## Steps

1. **Read what exists**: `.claude/product/*`, `.claude/standards.config.json` and the rules
   document it names, the design system (docs, tokens, a Design System artifact the user
   names), ADR folders. Summarise in five lines what is already settled.
2. **Goals** are shaped with `/deliver goal` (Stage 8 hands the design to it), not here.
   Lanes and spending limits belong to each machine, not the project: `/harness setup` asks
   for them (`<deliver>/../harness/reference/machine.md`).
3. **Autonomy.** Start from the baseline in `<deliver>/reference/autonomy.md`. Ask only about
   changes to it, one round (`implement` skill's `reference/questions.md` format):
   - sensitive paths (`high_risk_paths`), and whether they wait for the owner's merge or for a
     second independent review (`high_risk_review`); paths only the owner merges (`owner_paths`);
   - the size limit for auto-merge (`max_changed_lines`), or auto-merge off; whether code reaches
     the owner only when it has a significant clean-code problem (`code_quality: required`);
   - any extra decision class the owner wants to own (e.g. all copy, all new screens);
   - classes they would rather correct than be asked about (`decide_and_report`), and whether
     a PR carrying such a choice may still auto-merge; classes to ask about only when the choice
     is not obvious (`take_when_obvious`);
   - standing principles: the answers they already know they would give (libraries, what is
     configurable, parallel work against merge conflicts).
   Never loosen the baseline checklist beyond the two second-review settings; say so if asked.
4. **Show it** and write it only on the owner's confirmation. `autonomy.yaml` is a repo
   file: say it should be committed with the design work (this skill never commits).

## Rules

- The owner sets priorities and decision rights. Propose; never decide either.
- Keep both files short: they are read on every director pass and every lane's planning.
