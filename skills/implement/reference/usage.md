# Reference: token usage per slice

Each slice (one PR) gets a row with its token usage, an estimated cost per role and some
outcome signals. That lets you compare skill versions over time, and see where the tokens go
so the skill can be made cheaper. The data comes from Claude Code's own session transcripts
(`~/.claude/projects/**.jsonl`). It needs Python 3.9+ and nothing else; without Python,
`run.sh usage` prints "skipped" and the run carries on.

## What the orchestrator does

| When | Command (`REPO=<config.repo> bash <skill>/scripts/run.sh ...`) |
| --- | --- |
| plan starts for a slice | `begin <n> <slice> plan` (the mark, its `stage` event and `run.json`) |
| build: branch created | `begin <n> <slice> build` (the mark, its `stage` event and `run.json`'s branch, worktree and slot) |
| pr: PR opened | `pr-opened <n> <slice> <pr#>`: the `pr` mark, its events, then `usage collect --repo <repo> --issue <n> --slice <slice> --pr <pr#>` |
| PR merged at the user's request | `merged <n> <slice> <pr#> owner`: its events, then `usage collect ...` again (replaces the row) |

`<slice>` is the slice id (`74-2`), or `-` for an issue done in one PR (the issue number is
used). A mark records the time, `$CLAUDE_CODE_SESSION_ID`, the branch, the skill's version and
the ai-sdlc commit it was installed from.

**One build raised as two PRs:** `begin <n> <new slice> build` for the second PR once its branch
exists, then `pr-opened` for each under its own slice. Planning and building up to that mark stay
with the first slice; nothing is counted twice.

Attribution, the files written, cost, reports, backfill, the director's own usage and audits
of missing rows: `reference/ledger.md` (for the owner's questions about the ledger and for
changing the scripts; a run doesn't need it).
