---
name: standards
description: Use to check code against a repo's written naming, folder and style rules, and to fix what breaks them - on the current change before a code review, on a module, a folder or one rule, or across the whole repo as a periodic clean-up. Reads `.claude/standards.config.json` (offers to scaffold it). Sub-commands - check (default, changes nothing) and fix. Not for finding bugs (use /code-review) or for writing or changing the rules themselves.
---

# /standards — check code against the repo's rules, and fix it

Repo-agnostic: the rules, the checks and the list of known breaks all come from the repo.
`/implement` runs `check` on every change before its code review.

## Step 0 — config and rules (every invocation)

1. Read `.claude/standards.config.json` at the repo root (schema in
   `reference/config.md`). Missing → stop and offer to scaffold it; never invent rules or
   check commands.
2. Read the rules document it names, **in full**. It is the only source of rules, and so
   are its exemptions. Don't apply your own preferences: something that looks poor but
   breaks no rule is at most a suggestion, listed apart from the findings.

## Scope

| Argument | Files in scope |
| --- | --- |
| none | what differs from the default branch: committed, staged, unstaged and untracked |
| a path or a module name | the tracked and untracked files there |
| a rule id | every file that rule applies to |
| `all` | the whole repo |

The default branch is `origin/HEAD` (`git symbolic-ref refs/remotes/origin/HEAD`) unless
the user names another base. Never include generated files, build output or dependencies.

## check — the default; changes nothing

1. List the files in scope. None → say so and stop.
2. **Run the configured checks** whose `paths` match a file in scope. For a scoped run use
   `run_files` where the check has one (replace `{files}` with the matching files that
   still exist); otherwise, and for `all`, use `run`. Run from `dir` when set. A command
   that cannot run is reported as `NOT RUN` with the reason, never as passed.
3. **Judge by reading** whatever no check covers: for each rule not listed in a passing or
   failing check's `covers`, look at the files in scope. Read new files whole; for a
   changed file, the diff and enough around it. New, moved and renamed files get the
   folder and naming rules first: they are what drifts.
   For `all` or a large scope, search for each rule's pattern rather than reading every
   file, and say which rules were judged by search.
4. **Sort each finding:**
   - `new` — the change in scope introduced it;
   - `existing` — it was already on the default branch (check there, or find it in the
     violations list);
   - not a finding — an exemption in the rules document or in a check's exemption list
     covers it.
5. **Report**, findings first, one line each:
   `file:line — rule — problem — proposed fix — new|existing — mechanical|design|approval`
   - `mechanical`: a move or rename the compiler and tests can confirm;
   - `design`: the fix changes how code is put together (say, a static helper becoming an
     injected service);
   - `approval`: only an exemption or a new rule entry would settle it, or the fix needs a
     decision the rules don't make.

   Then: each check run with its result, and what was **not** judged. Nothing found →
   `NO FINDINGS`, still with the check results.

## fix — change the code, one batch at a time

1. Run `check` for the scope.
2. **Choose one batch:** one module or one rule, small enough to review as one pull
   request. For more than that, show the batches in order (follow the order in the
   violations list if it gives one) and recommend the first.
3. **Confirm** the batch and its list of changes before editing, unless the user's request
   already named exactly that batch, or these are `new` findings in a change that is being
   built now.
4. **Before editing:** the working tree holds nothing unrelated (ask if it does), and you
   are on a branch that follows the repo's convention, never the default branch. Compare
   the batch with other worktrees (`git worktree list`, then each one's `git status` and
   its diff from the default branch); if files overlap, say so and ask before going on.
5. **Fix, keeping behaviour exactly as it is:**
   - move files with `git mv`; update namespaces, imports, tests, exemption lists and any
     document that names what moved or was renamed;
   - nothing unrelated: no clean-up in passing;
   - never edit generated files;
   - leave alone anything outside code depends on by name (public API and wire contracts,
     database objects, configuration keys, stored values): report it as `approval`;
   - **never** add or widen an exemption, add a folder or word the rules don't list, or
     edit the rules to make a finding go away. Ask the user.
6. **Verify:** build and test the projects touched, and re-run the checks for the batch.
   The repo's own documents say which checks its pull requests need. A failure you caused
   is fixed before you report; one you did not is shown to be there without your change.
7. **Update the violations list** (remove what is fixed, correct the counts). Exemption
   lists may only shrink.
8. **Stop and report:** what moved or was renamed, check results, what remains, and
   anything left for a decision. Don't commit, push or open a pull request unless asked.
   When the batch finishes a module or rule with a measurable change (rules now met,
   suppressions or exemptions removed), offer a development-log chapter in one line (the
   `devlog` skill, kind `quality`, with the before and after counts); draft it only on a yes.

## Periodic clean-up

`/standards check all` gives the current list; `/standards fix <module or rule>` clears one
batch. Start each batch in a fresh session: the report and the violations list carry what
the next one needs.
