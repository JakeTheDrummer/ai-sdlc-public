# Reference: `.claude/harness.config.json`

What is true of the project on any computer. How many lanes run, the CPU and memory budget and
fixed worktrees belong to each machine: `reference/machine.md`.

```json
{
  "port_base": 5100,
  "port_block": 100,
  "ports": { "web": 80, "api": 10, "dashboard": 20 },
  "env": {
    "DB_NAME": "app_s{slot}",
    "REDIS_PREFIX": "s{slot}:",
    "S3_BUCKET": "media-s{slot}",
    "E2E_USER_PREFIX": "s{slot}-",
    "COMPOSE_PROJECT_NAME": "app-s{slot}",
    "API_URL": "http://localhost:{port:api}"
  },
  "jobs": {
    "jest":        { "cpu": 4, "ram_gb": 4 },
    "dotnet-test": { "cpu": 4, "ram_gb": 6 },
    "e2e-web":     { "cpu": 6, "ram_gb": 8, "exclusive": true }
  },
  "ci": {
    "cron": "0 3 * * *",
    "setup": [
      { "uses": "actions/setup-node@v4", "with": { "node-version": "24" } }
    ],
    "commands": ["npm ci", "npm test"]
  }
}
```

- `port_base`, `port_block` — slot *k* (1 to the machine's `lanes`) gets ports `port_base + k × port_block +
  offset`. Slot 0 is the main checkout, which keeps the app's own defaults. Blocks must not
  overlap ports the machine already uses.
- `ports` — name → offset within the block. Each becomes `<NAME>_PORT` in `.env.lane`
  (`web` → `WEB_PORT`). The app must read that variable (`/harness setup` checks).
- `env` — variable → template. `{slot}` is the slot number, `{port_base}` the slot's block
  start, `{port:<name>}` one of `ports`. Use it for database or schema names, key prefixes,
  buckets, compose or orchestrator project names, and **test-user prefixes** (so rate limits and
  seeded people never collide between lanes).
- `jobs` — every heavy command `budget.sh` may run: its `cpu` and `ram_gb` weight, and
  `exclusive: true` for one that must run alone (e.g. an end-to-end suite that binds fixed
  resources). Measure the weights once (peak cores and memory of one run); a machine that
  differs sets its own.
- `ci` — the daily scheduled workflow (`/harness ci`): `cron` (UTC), `setup` (GitHub Actions
  steps before the checks: toolchains, services), `commands` (run in order; the first
  failure fails the run).

## Derived settings (`<IMPLEMENT_HOME>/<owner>/<name>/harness/harness.env`)

The scripts read this file, never the JSON, so they need nothing beyond bash.
`scripts/machine.py derive` writes it from the config and `machine.json`, in this shape (names upper-cased, every character
other than letters and digits turned into `_`; values single-quoted when they hold anything
but digits):

```sh
CONFIG_SHA=<git hash-object .claude/harness.config.json>
MACHINE_SHA=<git hash-object --no-filters machine.json, or none>
SLOTS=3
PORT_BASE=5100
PORT_BLOCK=100
WORKTREE_1='.claude/worktrees/slot-1'
WORKTREE_2='.claude/worktrees/slot-2'
HPORT_WEB=80
HPORT_API=10
HPORT_DASHBOARD=20
HENV_DB_NAME='app_s{slot}'
HENV_REDIS_PREFIX='s{slot}:'
HENV_API_URL='http://localhost:{port:api}'
BUDGET_CPU=12
BUDGET_RAM_GB=24
JOB_JEST_CPU=4
JOB_JEST_RAM_GB=4
JOB_DOTNET_TEST_CPU=4
JOB_DOTNET_TEST_RAM_GB=6
JOB_E2E_WEB_CPU=6
JOB_E2E_WEB_RAM_GB=8
JOB_E2E_WEB_EXCLUSIVE=1
```

`budget.sh <job>` looks the job up by the same rule (`e2e-web` → `JOB_E2E_WEB_*`).
