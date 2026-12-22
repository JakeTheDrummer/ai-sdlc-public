# Sub-command: pr — commit, push, and open a PR that closes the issue

> **Tooling:** open the PR via the GitHub MCP server when available; `gh pr create` is the fallback. Commit/push are local git. Always target `config.repo` / `config.default_branch` from Step 0 in SKILL.md.

**Goal:** with the implementation done and verified, commit, push the branch, and (if the
user wants) open a PR against the repo's default branch that closes the issue on merge.
Every step is gated.

## Steps

1. **Ask once: commit, push and open the PR?** One question covering all three, with the
   commit message summarised in it, and, when `build` took screenshots, that they will be
   posted on the PR. Offer "commit, push and open the PR" (recommended),
   "also merge it" (only ever the user's choice, and only where the repo allows it), and
   "not yet". On "not yet", stop and leave the work uncommitted.

2. **Numbers.** With `config.docs.numbered`, run `doc_numbers.py check` (`reference/docs.md`,
   "Numbered entries") and renumber this branch's entries on a clash before committing. With
   `config.docs.decisions`, run `decision_pages.py check` too and fix what it names
   (`reference/docs.md`, "Decision pages").

3. **Commit** with a Conventional Commit. Scope from the issue's domain/area field (whichever
   entry of `config.select_fields` reads that way, typically named `Area` or `Feature`) if
   `config.select_fields` is non-empty; otherwise a short, sensible scope from the module
   actually touched:
   ```sh
   git add -A
   git commit -m "<type>(<area-or-scope>): <concise summary>" -m "Refs #<n>"
   ```
   Use `feat` / `fix` / `chore` to match the branch type (from `run.json`'s `issue.type`, `build.md` step 2). Split into multiple logical commits
   if the change is large. Show the message(s) before committing.

4. **Push** the branch:
   ```sh
   git push -u origin <type>/<config.branch_key>-<n>
   ```

5. **PR or not** — already answered in step 1; don't ask again. If the user wanted only a
   commit and push, stop and report the pushed branch URL.

6. **Open the PR** against `config.default_branch`, linked to the issue so merging closes it:
   ```sh
   gh pr create --repo <config.repo> --base <config.default_branch> \
     --head <type>/<config.branch_key>-<n> \
     --title "<type>(<area-or-scope>): <concise summary>" \
     --body "<PR body — see below>"
   ```
   PR body must include a closing keyword so the ticket auto-closes, **on the final or only
   PR for the issue**. A slice that is not the last says `Refs #<n>` instead and writes no
   closing keyword anywhere in the body, prose included (a keyword in prose can close the
   issue early). The repo's own rules for partial slices win over this template:
   ```md
   Closes #<n>

   ## What
   <what changed, briefly>

   ## Verification
   <how it was verified — tests run, the standards check where the repo has one,
   acceptance criteria met, and what was not checked>
   ```

   Where the brief has **Decided for you** entries, add them under a `## Decided for you`
   heading, one line each.

7. **Post the screenshots** — only when `build.md` step 12 took them. Run the `screenshots`
   skill's `post` for this PR; the approval in step 1 named them, so don't ask again. Code
   that changed on screen since the capture → capture again first. If posting fails (an old
   `gh`, an upload error), say so in the PR's Verification and carry on.

8. **Report** the PR URL, and log it in `run.md` (Stage: pr). Do **not** merge the PR
   unless the user chose that in step 1 or asks for it. Optionally, if the project moves items on
   PR-open rather than on merge, ask whether to update the board Status; otherwise leave the
   PR-merge automation to close the issue and move the card.

   **Development log.** After a merge, check for a milestone (the `devlog` skill's
   `reference/milestones.md`): this PR closed an epic's last child, or closed an issue that
   delivered UI functionality and kept screenshots, or completed significant quality work.
   If so, offer a chapter in one line ("add a development-log chapter for #<n>?"), drafted
   with `/devlog add` only on a yes (with `devlog: publish` in `autonomy.yaml`, publish it and
   say so). In lane mode, write the offer into `run.md`'s Log and the
   lane report instead; `/deliver` brings it to the owner.

9. **Record the PR and collect token usage**, in one call (no confirmation needed; it only
   reads transcripts and writes the run directory; `reference/usage.md`):
   ```sh
   REPO=<config.repo> bash <skill>/scripts/run.sh pr-opened <n> <slice> <pr#> [--draft]
   ```
   It emits `stage stage=pr` and `pr number=<pr#> draft=<…>`, marks `pr`, sets `Stage: pr`
   in `run.md`, logs the PR, then runs `usage collect … --pr <pr#>` and logs its one-line
   result (estimated cost, calls per role). Add that line to the report to the user. If it says "skipped" or "failed", say so in one line and carry on.
   When the user later asks you to merge the PR, run `run.sh merged <n> <slice> <pr#> owner`
   after the merge (the `merge` and `stage` events, then `collect` again, so review fixes and
   the merge are counted; it replaces the slice's row).

10. **Next slice in a new session.** If the issue has more slices, end by telling the user
   that the next one is best started in a fresh session with `/implement <n>` (it resumes
   from `run.md`), because this session's context would otherwise be re-read on every call
   of the next slice. Don't start the next slice's planning here unless they ask to.

## Merge method

Whenever this skill merges a PR (the user chose "also merge it", asked later, or a lane's
auto-merge), it uses the repo's method, never a fixed one:

1. `implement.config.json`'s `merge_method` (`merge`, `squash` or `rebase`) when set;
2. else the one method the repository allows
   (`gh repo view <repo> --json mergeCommitAllowed,squashMergeAllowed,rebaseMergeAllowed`);
3. else, when several are allowed, `merge`, and say once that `merge_method` can set it.

Just before merging, with `config.docs.numbered`: `git fetch origin` and `doc_numbers.py check`;
on a clash, renumber this branch's entries, commit, push, then merge (`reference/docs.md`,
"Numbered entries"). With `config.docs.decisions`, `decision_pages.py check` must say `ok` as well.

`gh pr merge <pr> --<method> --delete-branch`.

## Guardrails
- Never `git push --force`, never push to `config.default_branch`, never `gh pr merge` unless
  the user explicitly asks.
- If `git push` is rejected (branch protection, out-of-date), report it and ask how to
  proceed — don't force anything.
- Never target or push to a repo other than `config.repo`.

## Metrics (`reference/metrics.md`)

| Step | Emit / record |
| --- | --- |
| 6 | `emit <n> <slice> orchestrator stage stage=pr` and `emit … pr number=<k> draft=false` (done by `run.sh pr-opened`, step 9) |
| merge (when the user asks) | `emit … merge route=owner pr=<k>`, then `stage stage=merged` (done by `run.sh merged`) |

Both bundled steps emit before their `usage collect`, so the slice's row includes them.
