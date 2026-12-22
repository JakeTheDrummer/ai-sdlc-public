---
name: devlog
description: Use to keep a product's development log - a visual, private Claude artifact that tells, one chapter per milestone, what was built, how, what it cost and how it turned out (screenshots, or the features delivered), from the repo's own runs, tickets and PRs. Chapters are added only at milestones (a /deliver goal done, an epic closed, a piece of UI functionality delivered, a significant quality improvement), proposed to the owner first unless the repo's autonomy.yaml has `devlog publish`. Sub-commands - propose, add, seed, publish, edit. Repo-agnostic; each repo starts with an empty log. Not for per-slice reporting (that is /deliver's dashboard).
version: 1.3.0
user-invocable: true
argument-hint: "[propose | add <goal id | #epic | #issue> | seed | publish | edit <chapter id>]"
license: Apache 2.0
allowed-tools:
  - Bash(gh issue *)
  - Bash(gh pr *)
  - Bash(gh repo view *)
  - Bash(git *)
  - Bash(python *gather.py*)
  - Bash(python3 *gather.py*)
  - Bash(bash *run.sh*)
  - Read
  - Write
  - Edit
---

A visual progress log for one product: chapters that a person can scroll to see what was
built, how it was achieved, what it cost and how it looks now. It is written from facts the
runs recorded (the usage ledger, decisions, tickets, PRs, kept screenshots), never invented,
and only at milestones. The owner approves every chapter before it is published, unless they
chose `devlog: publish` ("Publishing without a yes").

`<skill>` is this skill's directory; `<implement>` is the sibling `implement` skill
(`<skill>/../implement`). The repo is `.claude/implement.config.json`'s `repo` (else
`gh repo view --json nameWithOwner`); run inside the repo's checkout.

## Where it lives

Outside the repo, per repo (`<root>` = `REPO=<repo> bash <implement>/scripts/run.sh root`):

```
<root>/devlog/
  entries.json        the log: product name, chapters newest first (shape: reference/chapter.md)
  img/<chapter-id>/   the chapter's pictures, copied from the slices' kept screenshots
  drafts/<id>.json    chapters proposed and not yet approved
  devlog.json         {"slug", "url"} of the artifact, once published
```

A new repo has none of this; the first approved chapter creates it. Bridge reads
`devlog.json` and `drafts/<id>.json` where they are: moving or reshaping them breaks
it. (Bridge is a separate companion app; nothing here needs it.)

## Sub-commands

| Command | Does |
| --- | --- |
| `propose` | look for milestones since the last chapter (`reference/milestones.md`); draft one chapter per milestone found and show them for approval |
| `add <goal id \| #epic \| #issue>` | draft a chapter for that milestone now |
| `seed` | for a repo starting its log: draft chapters for its already-closed epics (oldest first), to review one by one. Never published without approval |
| `publish` | write the approved chapters to the artifact (create it the first time) |
| `edit <id>` | change a chapter's words, pictures or title with the owner; republish |

## Drafting a chapter

1. **Gather the facts** for the milestone's tickets (the goal's or epic's children, or the
   one issue): `python <skill>/scripts/gather.py --repo <repo> --issues <n,n,...>` (or
   `--epic <n>`) prints JSON with every slice's ledger row, the totals, the PRs, the
   decisions recorded and the pictures kept. Without Python, read `<root>/usage.csv`,
   `<root>/decisions.csv` and `<root>/<n>/usage/<slice>-img/` directly and add up the same
   figures.
2. **Write the chapter** in the shape of `reference/chapter.md`: the title in the product's
   words (what a person can now do), **what was built** (2–4 sentences from the issues and PR
   summaries), **how** (approach, number of slices and PRs, notable decisions quoted from
   `decisions.csv` or the repo's decision log), **metrics** (from `gather.py`'s totals only),
   **outcome**: 2–6 pictures with captions when something visible changed (choose the ones
   that show the result best; never a picture of something else), else the features
   delivered as a short list. Links to the issues and PRs.
3. Save it as `drafts/<id>.json`, copy its pictures to `img/<id>/`, and **show it** to the
   owner: title, the paragraphs, the metrics line, the picture captions. Changes → edit the
   draft. **Approved** → move it into `entries.json` (newest first) and publish. Rejected →
   delete the draft and its pictures.

Rules: every number comes from `gather.py` or the files it reads; every sentence about what
was built comes from an issue, PR or decision. Unknown → say so or leave it out. No
screenshots of real people's data or secrets (`screenshots` skill's rules apply).

## Publishing without a yes (`devlog: publish`)

With `devlog: publish` in the repo's `.claude/product/autonomy.yaml`, a milestone's chapter is
drafted, checked and published in one go, then the owner is told in one line with the link.
Nothing else is relaxed: milestones only, every figure from `gather.py`, the rules above, and
`seed` still shows its drafts. In place of the owner's look, before publishing:

- read the draft against its sources once more: each sentence has an issue, PR or decision
  behind it, and each number is in `gather.py`'s output;
- open every picture: it shows what its caption says, and no real person's data or secrets;
- one chapter per milestone: where a chapter already covers these issues, edit it instead.

Anything that fails and can't be fixed from the files stays a draft, and the owner is told why.
`edit <id>` changes a published chapter afterwards.

## Publishing

Needs the Claude artifacts tools; without them, say the log was saved but not published.

A session may only upload files from its working folder, so publish from a staged copy:
`REPO=<repo> bash <implement>/scripts/run.sh stage <root>/devlog devlog` prints the staged
folder (`.claude/ai-sdlc-staging/devlog` in the repo, kept out of git, or under
`AI_SDLC_STAGING`); copy `<skill>/template/index.html` into it, upload from it, and remove
it afterwards with `run.sh stage --clean devlog`. If an upload is still refused, copy the
staged files to the session's own scratch folder and upload from that.

1. **First time** (no `devlog.json`): `publish_files` without a slug, title
   "<product> development log", files `index.html`, `entries.json` and every picture under
   `img/`, from the staged folder (each `as` its path relative to it).
   Save the returned slug and url in `devlog.json`; give the owner the link (it is private).
2. **Later:** `list_files` on the artifact, then `publish_files` with `slug`, its
   `base_version` and mode `patch`: `entries.json`, the new chapter's pictures, and
   `index.html` when the template in this skill has changed.

## Who calls it

- `/deliver` (a goal done, an epic closed) and `/implement pr` (after a merge that closes an
  epic, or a UI issue with screenshots), and `/standards fix` (a clean-up batch completed)
  each run `propose`'s check for their milestone and offer the chapter; nothing is drafted
  past "shall I add a chapter for …?" without the owner's yes, or, with `devlog: publish`, the
  chapter is published and the owner told.
- The owner, any time: `/devlog add …`.
