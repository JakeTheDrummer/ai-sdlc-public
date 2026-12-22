# Feedback: status, answers, notifications, digest

The owner interacts in Claude Code and looks at the dashboard. Both read the same files, so
their numbers agree.

## `/deliver status`

One screen, from the state files and `usage.py rollup`'s numbers, no new work. One block
per goal being delivered (the Now goals, highest first; `state.py lanes --by-goal` counts
each goal's lanes, `state.py lanes --goal <label>` lists them), then what they share:

```
G1 — <outcome>: 4 of 7 tickets closed · done_when 1 of 2 met
  Lanes: 1 #503 build (running 40 min) · 2 #502 parked D-502-1 (3 h)
    #503 https://claude.ai/artifact/… · #502 https://claude.ai/artifact/…   (ticket pages, when published)
G5 — <outcome> (by /deliver next, slot 2): 1 of 14 tickets closed · done_when 0 of 3 met
  Lanes: 2 #566 build (running 15 min)
Slots: 3 free · wip 2 of 3
Waiting on you: D-502-1 (#502, holds #503 after it) · merge #511 (risk HIGH: 3, 4)
Today: $23 of $60 · auto-merge on · daily CI green (03:00)
Since yesterday: 2 merged (1 auto), 3 decisions taken by agents, 1 asked of you
```

## Asking the owner

The director is where lanes' questions are answered, by clicking. At the end of a `start`,
`tick` or `status` that finds questions the owner has not been shown (`status`: every open
one), list them with
`python <implement>/scripts/questions.py open --root <root> --not-class merge_approval`
(most held first) and put them all in one round, as `implement`'s `reference/questions.md`
says ("Putting them to the user"), rendered from the records, never retyped. **The page
first:** a lane's round with a page file (`<root>/<n>/questions/page-<k>.html`) not yet
linked is published and linked first, and a round you write yourself whose page is due
(the repo's `explainer`) gets its page made, published and linked before it is asked (same
file, "The explainer page"), so the dialog and inbox carry its link; `render --as ask|form`
refuses until then:

- **No lane working** (all parked, done or none) and **at most 4** → the radio dialog:
  `AskUserQuestion` with the `questions` from `questions.py render <records> --as ask`.
  Nothing runs, so waiting on the dialog holds nothing up.
- **A lane working, or more than 4** → one form that doesn't block: `show_widget` with
  `questions.py render <records> --as form` (read its `elicitation` guidance first), then
  one short line and end the turn. The reply line goes through `questions.py parse-form`.
- **Neither tool** → `render --as md`, numbered, in full.

Each answer is then recorded as `answer` below, one call per id. A form skipped or left
unanswered answers nothing: owner decisions never default. `merge_approval` items are not
form questions: list each with its PR link (`render --as inbox`) and say to merge it, or to
answer `changes: <note>`.

## `/deliver answer <id> <answer>`

1. `python <implement>/scripts/questions.py answer <root>/<n>/questions/<id>.json "<answer>"
   --source <chat|github|design>` resolves `a`, `2`, a label or own words and prints the
   answer in full words; it refuses a merge approval's answer that isn't `changes: <note>`.
   An answer that is ambiguous → ask again, quoting it. (A question from before records
   existed has none: use its block in `inbox.md` and the lane's `run.md`.)
2. Write the printed words into the lane's `run.md` under *Product decisions*:
   `<id> → <answer in full words> (owner, <date>)`, and
   `REPO=<repo> ROLE=director bash <implement>/scripts/run.sh decision <n> <slice> <id> <class> owner answered "<answer>"`.
3. For `merge_approval`: the only answer is one that begins `changes:` —
   `answer D-511-3 changes: <note>`. Record it as in step 2, keeping the `changes:` prefix
   and the note word for word in `run.md` and `decisions.csv` (Bridge sends the same
   answer), then `gh pr comment <pr> --body "Changes requested by the owner (D-511-3): <note>"`.
   It is a **resume**, not a merge: the next tick dispatches the lane again, which addresses
   the note on the same PR and asks the risk check again (`implement` skill,
   `reference/lane.md`). To approve, the owner merges the PR themselves; `gh pr merge` is
   never run by the director, so any other answer ("yes", "merge") is not recorded: say so
   and leave the block. For `plan_approval`: approved → the lane continues; changes → put
   them in `run.md` *Notes for agents*. The owner answers it from the plan page the question
   links (`<implement>/reference/ticket-page.md`, "The plan for approval"); an answer given
   before that page was published is asked again with the link.
4. Remove the block from `inbox.md`, run `questions.py sync-run <run dir>` (the lane's *Waiting
   on the owner* section drops it), and log it
   (`python <skill>/scripts/state.py log --repo <repo> "<id> answered: <answer>"`). The next
   tick resumes the lane once all its decisions are answered. Several answers at once: `answer D-1 a, D-2 b`.

## Notifications

Only for what needs the owner or changes the plan: a new park, a lane that failed, a red
daily CI, a goal done, the day's budget reached. Use the app's push-notification tool when
there is one; otherwise say it at the top of the next status. One notification per event,
naming the id and what it holds.

## Digest (daily, or on request)

Write `<root>/deliver/digest.md` and show it: shipped (PRs merged, auto or by the owner),
parked and for how long, decisions taken by agents (count by class, with the reversed ones),
decisions waiting on the owner, spend against budget, quality (checks first-pass rate, review
findings, standards findings, auto-merges reverted), what is next. Every figure comes from
`usage.py rollup` or the state files.

## Goal summary (when a goal is done)

What shipped (issues, PRs), what min-scope cut, total and per-slice cost, elapsed time,
decisions (agent / owner, time waiting), quality, and proposed rule changes: classes the
owner always answered the same way (a candidate for `decide_and_report` or `agent_decides`),
answers that went against the recommendation for a shared reason (a candidate principle),
reported choices the owner reversed (a candidate to take back into `ask_*`), high-risk merges that
turned out trivial (a candidate for a larger `max_changed_lines`), repeated review findings
(a candidate for the standards). Propose; the owner decides. Then offer the goal's
development-log chapter (`loop.md`, "Development log").

## Cleaning up a done goal's pages

Last, once the goal is `done` (after the summary and the development-log offer):
`python <implement>/scripts/ticket.py artefacts --root <root> --goal <label>` lists the
private pages its tickets published and nobody has deleted: ticket pages and question pages,
one line each (`kind`, issues, slug, url). None → say nothing. Otherwise ask the owner once,
as a radio dialog: *"<label> is done. Delete its <k> pages (<t> ticket, <q> question)? The run
folders keep the record; the dashboard stops linking them."* Options: **Delete all**
(recommended), **Keep them**, or their own words naming the ones to keep.

On a yes, `delete_artifact` each slug (the artifacts tools ask the owner to confirm each
delete), and after each one that went through
`python <implement>/scripts/ticket.py deleted --root <root> --slug <slug>`, which records it
in the run (`ticket/page.json`, `run.md`'s `Ticket page:` line, the question records'
`explain.deleted`), so nothing links or republishes it again. One that fails stays listed: say
so in one line. Never delete without that answer, a page of a goal that is not done, a page
another goal's ticket still links (the command lists only this goal's), the dashboard or the
development log. A session without the artifacts tools leaves the offer for the next director
or `/deliver next` session that has them.
