# /devlog

A visual development log for a product: one chapter per milestone telling what was built,
how, what it cost and how it turned out, with screenshots where something visible changed.
It's a private Claude artifact, separate from `/deliver`'s metrics dashboard.

| Command | Does |
| --- | --- |
| `/devlog propose` | find milestones since the last chapter and draft their chapters for approval |
| `/devlog add <goal \| #epic \| #issue>` | draft a chapter for one milestone |
| `/devlog seed` | for a repo starting its log: draft chapters for epics already closed |
| `/devlog publish` | publish approved chapters (creates the artifact the first time) |
| `/devlog edit <id>` | change a chapter |

- **Milestones** ([reference/milestones.md](reference/milestones.md)): a `/deliver` goal done,
  an epic closed, a piece of UI functionality delivered, or a significant quality improvement.
  `/deliver`, `/implement` and `/standards` offer a chapter when they reach one; nothing is
  drafted or published without the owner's yes.
- **Facts only**: figures come from the usage ledger, decisions and GitHub
  (`scripts/gather.py`); measures older slices never recorded show "not recorded".
- **Per repo**: each repo's log lives in `~/.claude/implement/<owner>/<name>/devlog/` and
  starts empty. The page is [template/index.html](template/index.html); the chapter format is
  [reference/chapter.md](reference/chapter.md).
