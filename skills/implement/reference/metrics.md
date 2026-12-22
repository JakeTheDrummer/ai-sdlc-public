# Reference: metrics — what each role reports, and when

Every run (interactive or `--lane`) reports what happened as one-line events, and every
decision as a row, so cost, decisions, quality and iterations can be compared across slices,
skill versions and repos. **A report is a claim, not a measurement:** roles record what
happened (a verdict, a count from a tool's output); `usage.py` computes the numbers. Cost
never comes from an agent; it comes from the transcripts.

```sh
REPO=<config.repo> bash <skill>/scripts/run.sh emit <n> <slice> <role> <type> [key=value ...]
REPO=<config.repo> bash <skill>/scripts/run.sh decision <n> <slice> <id> <class> <agent|owner> <taken|asked|answered|reversed> [note]
```

`<slice>` as for `mark` (`74-2`, or `-`). Events go to `<root>/events.jsonl`, decisions to
`<root>/decisions.csv`. Each event automatically carries time, repo, issue, slice, session,
and the run's `Goal`/`Lane` from `run.md`: `goal` is the goal's label (the first word of
`Goal:`), `goal_uid` its permanent id (`Goal uid:`, else looked up in `<root>/goals/ids.tsv`;
the deliver skill's `reference/goals.md`). Values are numbers, `true`/`false` or short text;
never paste content (issue text, code, output) into an event or a note.

## Events

Batch them: emit at the step named, in the same Bash call as the step's other commands
where you can. One emit costs one short call; never re-read the log.

| type | role | when | keys |
| --- | --- | --- | --- |
| `stage` | orchestrator | with each `run.sh mark` | `stage=plan\|build\|pr\|merged` |
| `questions` | orchestrator | each round of questions put to the user | `count=<k>` |
| `plan_round` | orchestrator | each time a plan is shown for approval (first included) | `round=<k>` |
| `gatekeeper` | orchestrator | lane only: the gatekeeper's verdict | `verdict=APPROVE\|ESCALATE` |
| `build` | orchestrator | the implementer's reply | `status=DONE\|BLOCKED` |
| `block` | orchestrator | each `BLOCKED` | `reason=plan\|owner` |
| `design_check` | orchestrator | each design-check verdict | `verdict=ACCEPT\|REVISE\|REPLAN round=<k>` |
| `standards` | orchestrator | the standards check result | `new=<k> existing=<k> approval=<k>` |
| `review` | orchestrator | the code review result | `confirmed=<k> plausible=<k>` |
| `review_round` | orchestrator | each fix round sent to the implementer | `round=<k>` |
| `checks` | orchestrator | the full check set, each run | `first_pass=true\|false failed=<k>` |
| `checks` (scan) | `run.sh scan` | each full-set check's saved output (`build.md` step 11) | `check=<name> warnings=<k> runtime_errors=<k>` |
| `screenshots` | orchestrator | the capture's comparison | `dir=<pictures folder> diffs=<k> fix=<k>` |
| `escalation` | orchestrator | a step re-run on a stronger model | `model=<name>` |
| `pr` | orchestrator | PR opened or marked ready | `number=<k> draft=true\|false` |
| `risk` | orchestrator | lane only: the risk agent's verdict | `verdict=LOW\|HIGH failed=<line numbers>` |
| `quality` | orchestrator | lane only: the clean-code verdict | `verdict=CLEAN\|PROBLEMS count=<k> round=<r>` |
| `second_review` | orchestrator | lane only: the second review's verdict | `verdict=PASS\|FINDINGS count=<k> round=<r>` |
| `merge` | orchestrator | PR merged | `route=auto\|owner pr=<k>` |
| `ticket` | any | an issue raised from inside a run | `issue=<k> kind=agent-raised\|gap\|split` |
| `park` / `unpark` | via `run.sh park/unpark` | lane waits for / resumes after an owner decision | `decision=<id>` |
| `dispatch`, `lane_end` | director | `/deliver` starts or ends a lane | `slot=<k>` |

Use `ROLE=lane` in the environment for `park`, `unpark`, `decision` and `lane-end` in lane mode
(and for the bundled steps below).

## Bundled steps

Fixed sequences, one call each. They write exactly what the separate commands would, in the
same order; use them instead, so a coordinator spends fewer calls (each re-reads its context).

| Step | Does, in order | Replaces |
| --- | --- | --- |
| `run.sh begin <n> <slice> <stage> [--budget <usd>] [--goal <label>] [--slot <k>]` | `run.json` (stage and `stageSince`, the calling session, `mode`, `goal`; at plan, or while an issue field is null, the issue from GitHub; at build, branch, worktree and `--slot`); `Stage:`; `mark`; `emit … stage stage=<stage>`; with `--budget`, `usage collect --slice` and prints `budget: $<cost> of $<usd> ok\|over` | the stage start (`plan.md` step 0, `build.md` step 2; a lane's budget check) |
| `run.sh checks <n> <slice> <list> [--only a,b] [--warn RE] [--error RE]` | each check in `<list>` (`name<TAB>job\|-<TAB>command`), one at a time, with `./.env.lane` and `budget.sh <job>`; output kept in `<run dir>/checks/<name>.log`; `scan` of each; one `checks first_pass=<bool> failed=<k>`; one `run.md` Log line; exits 1 on a failure | `build.md` step 11's run, tee, scan, emit and log |
| `run.sh pr-opened <n> <slice> <pr> [--draft]` | `run.json` `pr` and stage; `emit … stage stage=pr`; `emit … pr number=<pr> draft=<bool>`; `mark … pr`; `Stage: pr`; Log line; `usage collect --pr` and its result in the Log | `pr.md` step 9, a lane's draft PR bookkeeping |
| `run.sh merged <n> <slice> <pr> <auto\|owner>` | `emit … merge route= pr=`; `emit … stage stage=merged`; `run.json` stage `merged` and outcome `done`; `Stage: merged`; Log line; `usage collect --pr` | the bookkeeping after a merge |
| `run.sh park` / `unpark <n> <slice> …` | as before, and `run.json`'s `parked` (`unpark` also clears an outcome `parked`) | |
| `run.sh lane-end <n> <slice> <parked\|failed>` | `run.json` `outcome`; a Log line; no event (the director emits `lane_end`) | the `LANE #n:` report line, for Bridge |
| `run.sh set <n> <slice> <field> <value>` | one `run.json` field (`null` clears it); refuses fields run.sh owns, `parked` and `sessions` | a hand edit |
| `run.sh manifest --all` | a `run.json` for every run (and slice) under the root that has none, filled in from `run.md`, `usage-marks.tsv` and `events.jsonl`; prints `manifest: wrote <k>, kept <m>` | |

## Decisions

Recorded when taken or asked, never reconstructed later. Ids are `D-<n>-<k>`, numbered in
the run. `<class>` is one of the classes in `.claude/product/autonomy.yaml` (shape:
the `deliver` skill's `reference/autonomy.md`); without that file, use
`implementation_within_brief` for technical choices and `user_visible_behaviour_not_in_ac`
for product ones.

| Who | When | Status |
| --- | --- | --- |
| planner | each entry under the brief's **Decisions already made** | `agent taken` |
| planner / orchestrator | each **Decided for you** entry; the summary starts `<principle id>:` or `reported:` | `agent taken` |
| planner / orchestrator | each question put to the owner | `owner asked` (a lane's or the director's needs its question record first: `reference/questions.md`) |
| orchestrator | the owner's answer, recorded in `run.md` too | `owner answered` |
| implementer | each deviation from the brief it made itself | `agent taken` |
| anyone | a later change that undoes a decision | `reversed` |

## Warnings and runtime errors

Save each full-set check's output and scan it:

```sh
<check command> 2>&1 | tee <run dir>/checks/<check>.log
REPO=<repo> bash <skill>/scripts/run.sh scan <n> <slice> <check> <run dir>/checks/<check>.log [--warn RE] [--error RE]
```

`--warn` / `--error` add the repo's own patterns (`implement.config.json` → `metrics`).
Warnings are counted against the default branch's own count for that check, recorded with
`run.sh baseline <check> <logfile>` when the check is run on a clean default branch (the
throwaway worktree of `agents.md` §5, or a downloaded daily CI log). Without a baseline the
slice shows its warnings but no "new warnings". Runtime errors are uncaught exceptions,
browser page errors and console errors seen while tests run the app; a hand check reports
its own as a count, emitted the same way (`checks check=hand runtime_errors=<k>`).

The columns `usage.py collect` derives from these records: `reference/ledger.md`.
