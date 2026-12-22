# Sub-command: prepare — raise a well-formed issue from a Markdown brief

> **Tooling:** prefer the GitHub MCP server for creating the issue and setting project fields; the `gh` commands shown are the fallback (see `reference/project.md`). All values below come from `config` (Step 0 in SKILL.md) — never hardcode a repo/area/owner here. `<skill>` is this skill's base directory.

**Goal:** turn a feature/bug brief (a `.md` path or pasted Markdown) into a well-formed
GitHub issue in `config.repo`, added to its configured Project (and iteration, if any) with
whatever fields the config declares. Only run this when there is no issue yet. If the user
already has an issue, skip to `plan`.

## Steps

1. **Read the brief.** If given a path, read it; if pasted, use it directly. Extract:
   description, requirements, acceptance criteria, and verification requirements. If any of
   those four are missing or vague, **ask the user before creating the issue** — a
   well-formed issue is the whole point of this step.

2. **Classify.** Decide, and confirm with the user in one round (`reference/questions.md`;
   with several board fields this is often more than four, so one message with your
   proposed value for each, which the user can accept with "all fine"):
   - **Type**: feature / bug / chore (drives the branch prefix later; recorded as a label, not in the title).
   - **Each field in `config.select_fields`** (e.g. `Area`, or `Feature` + `Aspect`): for
     every entry, ask which of its `options` applies. The config's options are normally
     enough; if `set` later rejects one, `gh-project.sh fields` shows the board's real ones.
     If `config.select_fields` is empty, skip this entirely.
   - **Size**: propose one from the project's Size scale (if it has one) with a one-line
     justification.
   - **Tags**: only if `config.labels` is non-empty — which apply (a change can be several).

3. **Draft the issue body** using this structure:

   ```md
   ## Summary
   <one-paragraph description>

   ## Requirements
   - <requirement>

   ## Acceptance criteria
   - [ ] <criterion>

   ## Verification
   - <how we prove it works: tests, manual steps, screenshots>

   ## Notes
   <only the lines that apply, e.g.:> Feature: <value> · Aspect: <value> · Size: <size> · Surfaces: <tags>

   Part of: #<parent>          <!-- only when it belongs to an epic -->
   Depends on: <#k, #m | none>
   ```

   Keep `Part of:` and `Depends on:` exactly in that form: `/deliver` reads them. Check the
   draft against the Definition of Ready (`reference/ready.md`) and ask for anything missing
   in the same round. Show the draft to the user and get a thumbs-up before creating it.

4. **Create the issue.**
   ```sh
   gh issue create --repo <config.repo> \
     --title "<concise title>" \
     --body-file <tmpfile> \
     --label "<type label>,<any config.labels that apply>"
   ```
   The title has no `<type>:` prefix. The type label is `enhancement` (feature), `bug` or
   `chore`. Before creating the issue, check it exists:
   `gh label list --repo <config.repo> --search <label> --json name -q '.[].name'`; if it is
   missing, `gh label create <label> --repo <config.repo>` and say so. Capture the new issue
   number and URL, then set the issue's Type field where the repo has one (it fails quietly
   where it has none):
   ```sh
   gh api -X PATCH repos/<config.repo>/issues/<n> -f type=<Feature|Bug|Task> 2>/dev/null || true
   ```
   (`feature` → `Feature`, `bug` → `Bug`, `chore` → `Task`.) `run.sh begin` reads the type
   from that field, else the label, into `run.json`.

5. **Add to the board and set fields** (see `reference/project.md`). Confirm before mutating:
   Run these in **one** Bash call (the board's ids are looked up once and cached in
   `board.tsv`; `<root>` is from `run.sh root`):
   ```sh
   export OWNER=<config.owner> PROJECT_NUMBER=<config.project_number> CACHE=<root>/board.tsv
   item=$(bash <skill>/scripts/gh-project.sh add <issue-url>)
   # only if config.iteration is non-null (a title, or @current):
   bash <skill>/scripts/gh-project.sh set "$item" Iteration "<config.iteration>"
   # once per entry in config.select_fields (Size included, if it is one), with the chosen value:
   bash <skill>/scripts/gh-project.sh set "$item" "<select_fields[i].name>" "<chosen value>"
   ```
   Skip any line whose config value is absent — don't invent a field the board doesn't have.
   Leave **Status** at its default backlog/todo column — build moves it to "doing" later.

6. **Start the run.** `REPO=<config.repo> bash <skill>/scripts/run.sh issue <n>`, then
   write the issue's title, url and body (the one you just created — no re-fetch) into
   `run.md`'s Issue section, and the board item id into State.

7. **Report** the issue URL and the fields you set. **Gate:** ask whether to proceed to
   `plan` now, or stop here.

## From a `/pm` breakdown — `prepare --breakdown <file>`

A parent and its children raised together, with **one** approval instead of one per ticket.
`<file>` is `/pm`'s output (its "Output" format). Needs Python 3; without it, raise them one by
one with the steps above, parent first, rewriting `Part of:` / `Depends on:` as you go.

1. **Check.** `python <skill>/scripts/breakdown.py check <file>`: the tickets in the order they
   will be raised, their dependencies, and each one's readiness gaps (R1 criteria, R2
   Verification, R3 Size). It exits 1 on a cycle or a missing ticket: fix the file first.
2. **One round** (`reference/questions.md`): the gaps, filled from the breakdown where it
   settles them; one value per `config.select_fields` entry for the whole set, plus any ticket
   that differs; the type when not `feature`; an existing epic to file under (`--parent <n>`)
   or a new parent; `config.labels` that apply to all. Show the table from step 1. The
   owner's yes covers every issue, label and board move named.
3. **Raise.** `REPO=<config.repo> python <skill>/scripts/breakdown.py raise <file> --repo
   <config.repo> [--parent <n>] [--type <t>] [--label <l>]...` (try `--dry-run` first when
   unsure). It raises the parent, then each child after what it depends on, with the real
   numbers in `Part of:` and `Depends on:`; prints `key, issue, url, size, priority, title`;
   and keeps `<file>.issues.json`, so a re-run after a failure raises only what is missing.
4. **Board**, in one Bash call: step 5 above for every issue it printed (`Size` from its line,
   the agreed `select_fields` values). Runs start later, when each ticket is planned.
5. **Report** the table of issues. Next: `/deliver goal` to put them under a goal, or
   `/deliver next` when they already belong to the active goal's epics.
