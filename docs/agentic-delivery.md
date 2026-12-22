# Agentic delivery

The design for moving the owner from scheduling every slice to defining the product and
answering escalations.

## The model

| Layer | Who | In this repo |
| --- | --- | --- |
| **Define** | the owner, with Claude, up front | `/product-design` (constitution stage writes `.claude/product/autonomy.yaml` and the first goals, kept outside the repo), `/pm`, `/standards`, `/screenshots` |
| **Deliver** | `/deliver`, a director run on a loop | `skills/deliver` |
| **Build** | one lane per ticket, in parallel, isolated | `/implement --lane`, `/harness`, agents `implement-gatekeeper`, `implement-risk`, `implement-quality`, `implement-second-review` |

Every role reports events and decisions (`skills/implement/reference/metrics.md`); the
usage ledger rolls them up per slice, and a dashboard shows cost, decisions, quality,
iterations and flow.

## Decisions

1. Lanes run as **local desktop sessions**.
2. CI runs **once a day on a schedule**, not per PR; each PR is gated by its full local
   check set. Everything is repo-agnostic and configured per repo.
3. Isolation is **slots plus Testcontainers** (ports, databases, prefixes and test users per
   lane).
4. **Auto-merge only low-risk changes** (the checklist in
   `skills/deliver/reference/autonomy.md`); everything else waits for the owner,
   who merges it or sends it back to its lane with `changes: <note>`.
5. **Owner decisions never expire**: a lane waits for the answer.
