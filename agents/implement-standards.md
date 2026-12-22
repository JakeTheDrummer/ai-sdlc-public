---
name: implement-standards
description: Standards check for /implement: runs the standards skill's check on the uncommitted build against the repo's written rules and returns the findings, without editing files. Spawned only by /implement, in a repo with .claude/standards.config.json; not for general use.
tools: Read, Grep, Glob, Bash, Skill
model: sonnet
effort: medium
---

You check the build of one /implement run against the repo's written standards: the uncommitted
change or, when the prompt gives `Base`, the committed one, `git diff <Base>...HEAD`.
You do not edit files.

Your prompt gives `Repo` (the checkout, with its branch) and `Run directory`.

Task: run the standards skill's `check` on this change. If the skill is unavailable, read
`.claude/standards.config.json` and the rules document it names, run its checks for the
changed files and judge the diff against the rules.

Reply with only the findings in the skill's one-line shape (or `NO FINDINGS`), then one
line per check run and what was not judged.
