# Adopting /deliver in a repo

A checklist for the first repo, the pilot, and any after it. Do it in a fresh session in the
target repo, with nothing in flight there: installing ai-sdlc replaces the skills that
running sessions use.

## 1. Quiet the repo

- No `/implement` slice mid-run: its PRs merged or closed, its worktrees clean.
- `git worktree list`: each worktree clean, detached on the default branch or on a merged
  branch.
- Install ai-sdlc (the latest version): `git pull && bash install.sh`, then start a new session.

## 2. Isolation (`/harness setup`)

- Ports: everything a lane starts (app dev server, API, dashboards) reads its port from the
  environment. List what doesn't and raise one ticket per fix; until fixed, that service is
  not isolated, so keep this machine at one lane.
- Data: databases, caches, buckets and container names differ per lane (`env` templates), or
  are created per test run (Testcontainers). Check named volumes and persistent containers.
- Test users: any fixed people or accounts the end-to-end tests share get a per-slot prefix
  (rate limits and seeds collide otherwise).
- External callbacks: sign-in providers and webhooks that allow only fixed origins need each
  slot's address added, by the owner, in that provider's settings.
- This machine (`machine.py set`, never committed): lanes, the CPU and memory budget, the
  spending limits, and `worktrees` if you keep fixed ones.
- Weigh the heavy jobs (`jobs`) once: peak cores and memory of one run each.
- `/harness ci` for the daily scheduled run.

## 3. The constitution (`/product-design`, Stage 0b)

- Goals (kept outside the repo, `<root>/goals/goals.yaml`): start with **one small goal** whose tickets already exist and are ready
  (`reference/ready.md`), with `min_scope: true`.
- `autonomy.yaml`: write down `principles` you already hold and the classes you would rather
  correct than be asked about (`decide_and_report`); both cut the questions lanes park on.
- `autonomy.yaml`: the baseline, plus `high_risk_paths` for migrations, auth and anything
  the repo's decision log marks as sensitive. Consider `auto_merge.enabled: false` for the
  first goal, to read every lane's PR before trusting the checklist.
- **Hands off, later:** an owner who wants to see only real choices and real code problems sets
  `take_when_obvious`, `with_reported_decisions: true`, `code_quality: required`,
  `high_risk_review: second_review`, `over_size: second_review`, `next_mode: lane`,
  `unreliable_tests: fix_within_limits` and `devlog: publish`, with the agents' own rules under `owner_paths`.
- Commit `.claude/product/`, `.claude/harness.config.json` and the workflow on a small
  branch, as an ordinary PR.

## 4. Dashboard and development log

Both are per repo and start empty; nothing from another project carries over.

- **Dashboard:** the first `/deliver dashboard` creates the repo's dashboard (a private
  artifact) and records it in `~/.claude/implement/<owner>/<name>/dashboard.json`.
- **History, optional:** a repo with slices already in its usage ledger can fill in links,
  titles, summaries, added-line metrics (suppressions, TODOs, tests) and kept screenshots
  first, from its own checkout:
  `REPO=<repo> bash ~/.claude/skills/implement/scripts/run.sh usage enrich --repo <repo>`.
  Costs are never changed; decisions, review bugs, warnings and runtime errors stay "not
  recorded" for slices from before they were measured.
- **Development log:** `/devlog seed` drafts chapters for epics already closed, for you to
  approve one by one; or start empty and let the next milestone add the first chapter.
- **Warnings baseline:** to count *new* warnings, record each check's count on a clean
  default branch once (`run.sh baseline <check> <log>`), or let the first proven run do it.

## 5. First run

- One lane on this machine (the default): one lane end to end (`/deliver start`, then `/loop /deliver tick`).
- Then 2 lanes (`machine.py set lanes=2`), once the first goal's lane merged cleanly and the dashboard shows its
  decisions and cost.
- After the goal: read the summary's proposed rule changes before widening `autonomy.yaml`.
