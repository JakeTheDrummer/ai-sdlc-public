# /harness

Lets several agent lanes build and test one repo at once on one machine without colliding,
and adds a daily scheduled CI run.

- **Slots.** Each lane (a git worktree) gets slot *k*: a block of ports and its own
  database, key prefixes, bucket and test-user prefix, written to `<worktree>/.env.lane`.
  Integration tests keep their own Testcontainers.
- **Budget.** Heavy jobs declare their CPU and memory weight; they start first come, first
  served, while they fit the machine's budget. An `exclusive` job runs alone. This replaces a
  single "one heavy job at a time" lock.
- **Daily CI.** A scheduled GitHub Actions workflow runs every check once a day on the
  default branch, opening a `daily-ci-failure` issue when it fails. `/deliver` pauses
  auto-merge while that issue is open.

| Command | Does |
| --- | --- |
| `/harness setup` | scaffold `.claude/harness.config.json`, check the app reads its ports and names from the environment, ask for this machine's settings (lanes, CPU and memory, spending) |
| `/harness status` | slots and their holders; jobs running and waiting |
| `/harness run <job> -- <cmd>` | run a heavy job under the budget |
| `/harness ci` | write `.github/workflows/ai-sdlc-daily.yml` from the template |

Project config: [reference/config.md](reference/config.md). This machine's settings, never
committed: [reference/machine.md](reference/machine.md). Scripts: `scripts/slot.sh`,
`scripts/budget.sh` (bash only), `scripts/machine.py`. State lives outside the repo under
`~/.claude/implement/<owner>/<name>/harness/`.
