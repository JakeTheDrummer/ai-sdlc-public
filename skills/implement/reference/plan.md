# Sub-command: plan — understand the issue and agree a plan

**Goal:** a build brief (or, Inline, a plan) the user explicitly approves, concrete enough
to build without a design decision. Read `reference/agents.md` first.

## Steps

0. **Begin the plan** (token usage, `reference/usage.md`; `run.json`, `reference/context.md`):
   once per slice, before any other work on it,
   `REPO=<config.repo> bash <skill>/scripts/run.sh begin <n> <slice> plan` (a lane adds
   `--goal <label> --budget <per_slice_usd>`; `<slice>` is the slice id such as `74-2`, or `-`
   when the issue is one PR). It marks the start, emits the `stage` event, sets `Stage: plan`
   and writes `run.json` (the issue's title, url and type from GitHub, the mode, the goal and
   this session). If it notes that this session already ran another slice, pass the
   fresh-session suggestion on to the user in one line (SKILL.md Step 0, item 5) and carry on
   unless they switch.

1. **Load the issue once.** Step 0's `run.sh issue <n> --load` has written its title, url and
   body verbatim into `run.md`. Still empty (the fetch failed) → `gh issue view <n> --repo
   <config.repo> --json number,title,body,labels,url` and write them yourself. If it is filled,
   use it; don't re-fetch. (Re-fetch only if the user says the issue changed.)

2. **Pick the tier** (`agents.md` §1), tell the user in one line, record it in `run.md`.

3. **Inline:** read `repo-context.md` if fresh, then the code you will change and the
   neighbouring example; ask the user the product decisions that are theirs (same rule as
   the planner's "Who decides": never assumed) in one round, with context, per
   `reference/questions.md` (records, and the explainer page first when it is due); record
   them, and go to step 5. The plan you write is `brief.md` in the run directory, in the
   planner's layout (`agents/implement-planner.md`, "B. `BRIEF`", including **In short** and
   any **Pictures**), with `Brief: brief.md (status: awaiting approval)` in `run.md` State.

4. **Sub-agent tiers:** spawn the planner (`agents.md` §2–3). Don't read the codebase
   yourself in parallel. Handle `QUESTIONS` and the brief's **Product decisions** with the
   user, recording every answer in `run.md`. A repo whose `CLAUDE.md` says to ask the
   product owner about open choices makes this mandatory.

5. **Publish the plan, then plan mode, once.** First put the whole plan where the owner can
   read it (`reference/ticket-page.md`, "The plan for approval"): `run.sh plan-page <n>`,
   publish the printed file, `run.sh plan-page <n> --link <url> <slug> <version>`, and keep
   the `plan page: <url>` it prints. No artifacts tools in this session: say so to the user
   and that the plan is only in `brief.md`. Never ask for approval before this step.
   Open the plan with *"The full plan: <url>"*, then end it with what approval starts, so one approval covers it:
   *"Approving this plan starts the build: move #<n> to <doing column>, create
   `<branch>` from `origin/<default>`, and build it (tier, models)."* Leave this out only
   when the user ran `plan` on its own. Sub-agent tiers: the planner's summary, the confirmed decisions,
   what was **Decided for you** (one line each),
   docs to update, and the path of `brief.md` — never the brief itself. Inline: the plan
   file carries the same summary as the page and the link; the page shows the whole of
   `brief.md` (files to change, tests, verification commands, how each acceptance criterion
   is met, risks).

6. **Iterate** until the user approves: feedback goes to the planner (`Task: feedback`)
   (Inline: you revise `brief.md`), then `run.sh plan-page` and publish again, and you show
   only what changed, with the link. Confirmations that change nothing are recorded in
   `run.md` without waking the planner (`agents.md` §3). If a plan keeps going wrong, say so and let the user
   decide; never raise the effort or model yourself.

7. **Gate — the approval is the go-ahead.** Mark the brief approved in `run.md`
   (`Brief: brief.md (status: approved <date>)`); the page folds the plan under *The full
   agreed plan* at the next re-make.
   - **Full flow:** approving the plan (exiting plan mode) is the user's confirmation to
     build, including the board move and the branch it named. Go straight into `build`;
     **do not ask "shall I start the build?" again**, and don't re-confirm the board move or
     branch. Record "build approved with plan" in `run.md`.
   - **`plan` run on its own:** stop after approval and say that `/implement build <n>`
     continues; that later invocation is the go-ahead.
   - Ask again only if something the approval named has changed since (the branch already
     exists, the tree is dirty, the doing column is ambiguous) or the user's approval
     message said to wait.

## Metrics (`reference/metrics.md`)

Emit with the step's own commands; never a call of its own when one is already running.

| Step | Emit / record |
| --- | --- |
| 0 | `emit <n> <slice> orchestrator stage stage=plan` |
| 3, 4 (each round of questions) | `emit … questions count=<k>`; each question → `decision … <id> <class> owner asked` |
| answers recorded in `run.md` | `decision … <id> <class> owner answered` |
| 5, 6 (each plan shown) | `emit … plan_round round=<k>` |
