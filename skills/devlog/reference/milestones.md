# What earns a chapter

A chapter marks something a person would point to in a review of the product's progress.
Small work never gets its own chapter; it is mentioned in the next real one if it matters.

| Milestone | Detected by | The chapter covers |
| --- | --- | --- |
| **Goal done** | `/deliver` marks a goal `done` (a `done` event in `<root>/goals/history.jsonl`) | the goal's in-scope tickets |
| **Epic closed** | a parent issue closes (`gh issue view <n> --json state,closedAt`) and its children (`Part of: #n`) are closed | the epic and its children |
| **UI functionality delivered** | an issue closes whose slices kept screenshots (`images` > 0 in `usage.csv`), and it adds or reshapes a screen, flow or component a person uses (not a spacing or wording tweak) | that issue; or, when it is one of an epic's children, wait for the epic unless the epic is weeks away and this screen stands on its own |
| **Significant quality improvement** | a `/standards fix` batch completes, or an issue labelled quality, tech-debt, refactor, performance or security closes, **with a measurable change** (rules now met, suppressions removed, warnings down, tests up, a check made faster) | that batch or issue, with the before and after figures |

## `propose` — finding milestones since the last chapter

1. The last chapter's end date (`entries.json`; none → the repo's first slice in `usage.csv`).
2. Since then: goals marked done (`done` events in `<root>/goals/history.jsonl`, or the
   `<root>/deliver/state.md` log before goals had a history), epics closed
   (`gh issue list --state closed --search "closed:>=<date>"`, keeping issues that other
   issues name in `Part of:`), UI issues closed with pictures, quality work closed (labels
   above, `/standards` batches in `<root>` logs).
3. Drop anything a chapter already covers (its `issues`), and anything that is part of an
   epic still open (it joins the epic's chapter), unless it is UI functionality that stands
   on its own.
4. Merge milestones that overlap (an epic that completes a goal is one chapter, kind `goal`).
5. Draft each one and show them together. "No milestone since <date>" is a fine answer.

## `seed` — a repo's first log

For a repo that already has history: closed epics, oldest first, each drafted as above from
whatever the ledger and GitHub still hold. Older slices have no decisions or review figures
and may have no pictures: say so in the chapter's metrics ("not recorded"), never estimate
them. Show the drafts in batches of three; publish only approved ones.
