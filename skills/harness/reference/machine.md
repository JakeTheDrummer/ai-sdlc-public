# Reference: this machine's settings (`machine.json`)

How many lanes run, what heavy checks may use and what may be spent depend on whose computer
it is and who pays, not on the project. They live outside the repository, one file per
project on each machine, so changing them needs no commit and affects nobody else:

`<IMPLEMENT_HOME>/<owner>/<name>/machine.json`

```json
{
  "lanes": 3,
  "budget": { "cpu": 12, "ram_gb": 24 },
  "spend": { "per_slice_usd": 15, "per_day_usd": 60 },
  "worktrees": { "1": ".claude/worktrees/slot-1", "2": ".claude/worktrees/slot-2" },
  "lane_model": "auto",
  "port_base": 5100,
  "jobs": { "jest": { "cpu": 4 } }
}
```

Every key is optional:

- `lanes` — how many lanes run at once, each in its own slot. Default 1.
- `slots` — how many slots exist, when that is more than `lanes`: a parked lane keeps its slot
  while another runs. Default: as many as `lanes`.
- `budget` — what heavy jobs may use at once, in processors and GB of RAM (whole numbers).
  Without one, heavy jobs run one at a time.
- `spend` — a lane that passes `per_slice_usd` stops and parks for the owner (default 15); the
  director dispatches nothing more today past `per_day_usd` (default 60).
- `worktrees` — slot → a **fixed** worktree (relative to the main checkout, or absolute), for
  someone who keeps long-lived worktrees and never creates or deletes them. That worktree
  always takes its slot and no other worktree does; `/deliver` starts each lane in its slot's
  fixed worktree (switching its branch) instead of creating one. Slots without an entry work
  as usual.
- `lane_model` — the lane coordinator's model: `auto` (default; the director picks per lane),
  `sonnet` or `opus`.
- `port_base` — only when the project's own ports are taken on this machine.
- `jobs` — a job's weight where this machine differs from the project's; only `cpu` and
  `ram_gb`, and only jobs the project lists.

Any other key is refused. What agents may decide or merge is the project's
(`.claude/product/autonomy.yaml`), and a machine file can never change it.

**Which value holds:** this file, then a value the project still has committed (`slots`,
`worktrees` and `budget` in `harness.config.json`; `wip_limit`, `budget` and `lane_model` in
`autonomy.yaml`, as projects from before 2.40.0 have), then the default.

## `machine.py`

Run in the repo (or one of its worktrees); `REPO` or `--repo` when it has no
`implement.config.json`:

```sh
python <harness>/scripts/machine.py show                      # what is in force, and from where
python <harness>/scripts/machine.py get spend.per_day_usd     # one value
python <harness>/scripts/machine.py set lanes=3 budget.cpu=12 # change it here, for this machine only
python <harness>/scripts/machine.py unset lane_model
python <harness>/scripts/machine.py adopt                     # first time: copy the project's committed values
python <harness>/scripts/machine.py derive                    # after editing the file by hand
```

`set`, `unset`, `adopt` and `derive` also write `harness.env` (`reference/config.md`, "Derived
settings") when the project has a harness. The slots can't
drop below one that is held: to run fewer lanes meanwhile, keep it (`set lanes=1 slots=3`).
Change this file only when the owner asks for it.

## Moving a project's machine settings out

1. On each machine that runs lanes: `machine.py adopt`, so nothing changes for it.
2. In one pull request, remove `slots`, `worktrees` and `budget` from `harness.config.json`
   and `wip_limit`, `budget` and `lane_model` from `autonomy.yaml`.
3. Once it is merged, `machine.py derive` on each machine, with no lane running: a worktree
   still on the old commit has the old config, and the scripts refuse settings that don't match.
