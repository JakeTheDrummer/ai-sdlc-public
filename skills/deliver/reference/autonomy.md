# Reference: `.claude/product/autonomy.yaml` and the low-risk checklist

What agents may decide alone, what they bring to the owner, and when a change may merge
without the owner. Read by the planner, the `implement-gatekeeper` and `implement-risk`
agents, and `/deliver`. Written by `/product-design`'s constitution stage; changed only with
the owner's confirmation.

```yaml
principles: []                     # the owner's standing answers, one line each ("Standing principles")
                                   #   - "P1: Prefer the industry-standard library to our own code"
agent_decides:                     # taken and recorded (run.sh decision ... by=agent)
  - implementation_within_brief    # naming, helper split, test shape, within the standards
  - pattern_from_adr_or_exemplar   # cite the ADR or exemplar file
  - split_ticket_when: "brief exceeds L or touches more than two areas"
decide_and_report: []              # the agent takes its recommendation and says so ("Decide and report")
                                   #   - user_visible_behaviour_not_in_ac
                                   #   - copy_and_wording_not_in_design
                                   #   - new_pattern
take_when_obvious: []              # asked only when the choice is not obvious ("Obvious choices")
                                   #   - user_visible_behaviour_not_in_ac
ask_product_owner:                 # the lane parks until answered; never defaulted
  - user_visible_behaviour_not_in_ac
  - copy_and_wording_not_in_design
  - priority_or_scope_change
ask_architect:                     # the lane parks until answered; never defaulted
  - new_dependency
  - new_pattern
  - api_contract_or_migration: { unless_adr: true }
  - security_or_permissions
  - standards_exemption
auto_approve_plan_when:            # the gatekeeper's test
  tier: [inline, standard]         # add complex to approve those too when nothing is left to ask
  open_owner_decisions: 0
  overlaps_running_lane: false
follow_ups: list_in_pr             # findings outside a lane's brief (review, standards, notes):
                                   #   list_in_pr - listed in the PR's "Follow-ups" section (default)
                                   #   ticket     - raised as issues labelled follow_up_label, triage only
                                   #   ask        - asked of the owner at the PR, nothing raised
follow_up_label: agent-raised      # used only with `ticket`
pr:
  open: draft
  ready_when: [full_local_checks]
auto_merge:
  enabled: true
  when_risk: low                   # the only value; see the checklist below
  high_risk_paths: []              # sensitive globs, e.g. db/migrations/**
  high_risk_review: owner          # owner: the owner merges | second_review: an independent review instead
  owner_paths: []                  # globs the owner always merges, whatever high_risk_review says
  with_reported_decisions: false   # true: a PR with "Decided for you" entries may still auto-merge
  max_changed_lines: 400
  over_size: owner                 # owner | second_review: what a PR over max_changed_lines needs
  generated: []                    # globs left out of the size count (clients, snapshots, lock files)
  code_quality: "off"              # required: no merge without the clean-code verdict ("Code quality")
unreliable_tests: ask              # fix_within_limits: a lane may repair an existing test that fails at
                                   #   random and blocks its checks ("Unreliable existing tests")
next_mode: interactive             # lane: `/deliver next` builds as a lane without being told --lane
devlog: propose                    # publish: milestone chapters go up without a yes, then the owner is told
context_limit:                     # context tokens per call before a fresh session takes over
  director: 200000                 #   checked at the end of every /deliver invocation
                                   # lanes have no limit: they run their slice in one session and
                                   #   Claude Code compacts near the model's window (lane.md,
                                   #   "Long sessions"); a `lane:` key here is ignored
lane_tools:                        # what a lane session loads (dispatch.md, "A slimmer lane session")
  slim: true                       #   false: lanes load everything the owner's setup has
  keep_plugins: []                 #   plugin ids lanes keep, e.g. figma@synced
  keep_skills: []                  #   personal skills lanes keep (ai-sdlc's and Claude Code's own always stay)
  claude_ai_connectors: auto       #   auto (on only when screenshots compare with Figma designs) | on | off
  deny_mcp: [claude-artifacts, scheduled-tasks, mcp-registry]   # app servers whose tools lanes never use
```

`principles`, `decide_and_report`, `take_when_obvious`, every `auto_merge` key but `enabled`,
`unreliable_tests`, `next_mode`, `devlog` and every key from `context_limit` down are optional; a missing one takes the value shown.

How many lanes run, the spending limits and the lane model are not here: they belong to each
machine (`<harness>/reference/machine.md`; `python <harness>/scripts/machine.py show`). A project
from before 2.40.0 may still have `wip_limit`, `budget` and `lane_model` in this file; they
hold only where the machine sets none.

## Who decides (read before anything is asked)

The planner (and an Inline run's orchestrator) takes each open choice through these in order
and stops at the first that fits. A question reaches the owner only from the last step.

1. **A file settles it** (the issue, design, ADR, an accepted entry in the repo's decision log,
   standards, `run.md`): apply it, quoting it. What a file settles is no longer a decision,
   whatever its class.
2. **`agent_decides`** covers it: take it.
3. **A principle settles it**, and its class is not one the owner is always asked (below):
   take it, citing the principle's id.
4. **Its class is in `decide_and_report`** and the choice is reversible: take the
   recommended option.
5. **Its class is in `take_when_obvious`** and the choice is obvious (below): take it.
6. **Otherwise ask.** Where a principle points at one option, recommend that one and cite it.

**Always asked**, whatever `principles`, `decide_and_report` or `take_when_obvious` say:
`security_or_permissions`, `new_dependency`, `api_contract_or_migration` (an ADR still
settles it where `unless_adr` is set), `priority_or_scope_change`, `standards_exemption`,
`plan_approval`, `merge_approval`, `code_quality` and `budget`. A class listed both in
`decide_and_report` and in an `ask_*` list is asked: to delegate it, take it out of the
`ask_*` list. A class in `take_when_obvious` stays in its `ask_*` list: that is where its
other choices go.

## Obvious choices

For an owner who wants to see only the choices worth their time. A choice is **obvious** only
when **all** of these hold:

- the issue, the design, an earlier decision or a principle points to one option;
- every other option is plainly worse for the person using it, not just different;
- it is reversible ("Decide and report", below).

The planner judges it first and writes why; the gatekeeper judges it again on its own. If
they disagree, it is not obvious and the owner is asked. "I would recommend it" is no reason:
every question has a recommendation. Two layouts, wordings with a different meaning, or
answers to who is told what, that a reasonable person could choose between are not obvious.

## Standing principles

The owner's answers to questions that would otherwise come up ticket after ticket, one line
each with an id (`P1: …`). A principle is the owner's written word, like a design or an ADR.
It settles only what it plainly says: where two principles pull apart, or applying one means
interpreting it, ask. Only the owner adds, changes or removes one.

## Decide and report

For classes the owner would rather correct than be asked about. A choice is **reversible**
only if changing it later is an ordinary code or text edit: no stored data or format, no
published contract, nothing sent outside, no work thrown away beyond the lines themselves.
Anything else is asked.

Each choice taken this way, or by a principle, is recorded
(`run.sh decision … agent taken "<P-id, reported or obvious>: <summary>"`) and listed under **Decided
for you** in the brief and the PR: the choice, what else was possible, and what changing it
touches. It is never recorded or described as the owner's answer. The owner changes one by
saying so on the PR (a lane: `changes: <note>` on the merge approval) or, after a merge, with
a ticket. While `auto_merge.with_reported_decisions` is `false`, a PR carrying a choice taken
under `decide_and_report` or `take_when_obvious` waits for the owner's merge, so it is seen first; choices settled
by a principle don't hold a PR.

## Follow-ups (findings outside a lane's brief)

A lane fixes a review or standards finding itself only when the fix stays inside the brief's
files. Anything else is a follow-up, handled as `follow_ups` says, and **only** as it says:

| `follow_ups` | The lane |
| --- | --- |
| `list_in_pr` (default, also when the key is missing) | lists each under `## Follow-ups` in its PR (file, finding, suggested next step); raises nothing |
| `ticket` | raises one issue each, labelled `follow_up_label`, in the board's triage/backlog column, outside any goal; lists them in the PR too |
| `ask` | lists them in the PR and adds one owner question at the PR ("raise tickets for these?"); raises nothing until answered |

Older files: `follow_up_tickets` under `agent_decides` means `ticket`. Any other follow-up
wording under `agent_decides` is not understood: the lane uses `list_in_pr` and says so.

## Decision classes

Every decision recorded with `run.sh decision` names one class from the lists above
(`implementation_within_brief`, `user_visible_behaviour_not_in_ac`, ...). One class is the
director's own and needs no listing: `model_choice`, the model it picks for a lane's
coordinator (`dispatch.md`), always taken by the agent within the machine's `lane_model`, and recorded with
its reason. A decision that
no step of "Who decides" covers goes to the owner. The test for whether something is a
decision at all: **would two reasonable options change what a user, operator or future
engineer experiences?** If not, it is `implementation_within_brief`.

**Owner decisions are never defaulted** (what `principles` and `decide_and_report` delegate
is not an owner decision: the owner decided it in advance). A lane that needs one parks
(`run.sh park`), frees its slot and waits, however long that takes. There is no timeout.

## Code quality

With `auto_merge.code_quality: required`, a lane asks `implement-quality` for a verdict on
the final code before it merges. It reports only significant problems (its agent file lists
the five kinds). The lane fixes them once; what is left after that round goes to the owner as
a question of class `code_quality`, with the excerpt, the problem and the suggested fix,
never the whole diff.

## Second review

Where `high_risk_review` or `over_size` is `second_review`, `implement-second-review` (a
stronger model, not shown the first review) stands in for the owner's merge on that line. A
finding the lane agrees with is fixed and reviewed again by a fresh one, up to four rounds for
a PR. A finding the lane disputes or one marked `owner` goes to the owner at once, whatever the
round, and so does anything the fourth round finds, because no one independent would read its
fix. When only words in documents or comments were wrong, the
review passes and the lane corrects them without another round; the risk check confirms that
nothing else changed. It never stands in for `owner_paths`: list there the rules the agents work under (the repo's
agent configuration, CI, standards and product documents), so that no agent merges a change
to its own limits.

## Unreliable existing tests

An existing test that fails at random leaves a lane stuck: left alone it fails the check set,
fixed it breaks the plan's scope (line 4 below). With `unreliable_tests: ask` (the default) the
owner decides each time. With `fix_within_limits` the lane may repair it in its own PR when
**all** of these hold:

1. Only test files change: no product code, and no setup or helper that other tests share.
2. The same test is **proven** to fail on a clean copy of the PR's base, without the ticket's
   changes.
3. What it asserts stays the same or gets stricter. It is not skipped, deleted, retried, or
   given a longer wait or a wider tolerance that hides the failure.
4. At most 20 changed lines (additions + deletions) for all such repairs in the PR.
5. The test does not exist to prove a safeguard: a stop, a limit, consent, blocking,
   permissions, or anything the `ask_*` lists name as safety.

The gatekeeper approves the repair as an addition to the plan, then the second review always
runs, whatever the PR's size and paths, and judges the repair too. Either may send it to the
owner, and any doubt does. The repair is listed under "Decided for you" in the PR.

## Baseline low-risk checklist (auto-merge)

A change auto-merges only if **every** line holds. A repo may tighten this list in
`autonomy.yaml` (more `high_risk_paths`, a smaller `max_changed_lines`, `enabled: false`).
Only lines 3 and 4 can be met another way, by a second review (line 4 also by an approved test
repair, above), and only where the owner chose it. Nothing else loosens it.

1. **Decisions:** no owner decision was taken in the lane, other than ones the owner answered;
   and nothing taken under `decide_and_report` or `take_when_obvious`, unless
   `auto_merge.with_reported_decisions`.
2. **Plan:** approved by the gatekeeper within `auto_approve_plan_when`; no design-check
   `REPLAN`.
3. **What it touches:** no migration, API or event contract, auth, permissions, payments,
   secrets, CI configuration or new dependency; no path matching `high_risk_paths`; or, with
   `high_risk_review: second_review`, a second review that passed on the final code. A path
   matching `owner_paths` always waits for the owner.
4. **Size:** changed lines (additions + deletions, without `generated` files) ≤
   `max_changed_lines`, or, with `over_size: second_review`, a second review that passed; only
   files the brief listed (plus their tests), or an approved repair of an unreliable test.
5. **Quality:** full local check set green (where the repo's docs say which checks a PR needs,
   that set); no `new` standards findings; no confirmed review bug left open; screenshots
   match the design where there is one (no open `fix`); with `code_quality: required`, a
   `CLEAN` verdict on the final code, or the owner's answer accepting what is left.
6. **Branch state:** contains the current default branch (merged in, never a force-pushed rebase) with the affected checks re-run;
   the latest daily CI run is green (no open `daily-ci-failure` issue), and the default
   branch's latest finished build did not fail (cancelled ones don't count).

Anything else → the PR waits for the owner's merge, and the board names the failed lines.
