# Reference: keeping project docs current

`config.docs.files` lists the standing docs a repo keeps current (architecture, schema,
API, requirements…). This runs during `build`, after verification and before code review.

**One exception, ordering only:** a doc that a test or architecture check *reads* (a
permission matrix, a catalogue it parses) is edited first, before the implementer runs,
because the tests cannot pass without it. The brief lists these under "Docs that tests
read".

1. `config.docs` absent or `files` empty → skip silently.
2. Otherwise start from the implementer's "Docs possibly stale" line (`report.md`) and the
   brief's "Docs to update", and check whether the change really affects what each listed
   file describes (a new domain, data flow, dependency, endpoint, schema, requirement
   status). A same-file bug fix usually doesn't. If nothing is stale, say so in one line.
3. If something is stale:
   - `auto_update: true` — update it as part of this build: the sentence, row or list item
     that is now wrong, not a rewrite. Mention it in the build summary.
   - otherwise — ask once in the build's gate. If declined, note the stale doc on the PR.
4. Read the current text before editing; make the smallest accurate edit. Never touch a
   doc not listed in `config.docs.files`.

Read only the section a doc edit touches (grep for the heading first), not whole docs.

## A ticket built as several PRs

- **Each PR** updates what describes the behaviour it changes: the contract, a setting, a
  command, a schema. A document is never left saying something false about code that has merged.
- **The last PR** (the one that closes the issue) brings the rest up to date once: requirement
  and roadmap statuses, readmes, indexes, overviews, "not built yet" lines. Search all of
  `docs.files` and the readmes for the ticket's number, the names it introduced or removed, and
  words such as "planned" and "not built" beside them, and fix what is stale in one go. The
  earlier PRs leave these alone, and their reviews don't ask for them.
- A ticket built as one PR does both.

## Numbered entries

A doc in `config.docs.numbered` (a decision log, numbered questions) gives each entry a
number by hand. Parallel branches each see only their own copy, so two can take the same
number, and an epic branch can hold numbers for weeks that the default branch never sees.
`<skill>/scripts/doc_numbers.py` reads every branch the clone knows (origin's, fetched first, and
the local ones, so lanes in other worktrees count too) and the uncommitted checkout.

- **Taking a number.** Every new numbered entry takes the number from
  `python3 <skill>/scripts/doc_numbers.py next` (one more than the highest used on any branch),
  never from the highest in this checkout; several new entries count on from it. This holds
  outside `build` too: any session on the repo that adds a numbered entry.
- **Checking.** `python3 <skill>/scripts/doc_numbers.py check` before the commit in `pr` and
  again just before any merge (`pr.md`, `lane.md`), since another branch may have taken the
  number meanwhile. It exits 1 on a number this branch adds that another branch also added
  since the two diverged, or a number this checkout uses twice; it prints the free numbers
  to use. Then renumber **this branch's** entries (never the other branch's) and every
  reference to them that this branch adds (grep the branch's diff for the old number, e.g.
  "decision 390"), re-run `check`, and say on the PR which numbers moved. A pushed branch
  gets the fix as a new commit, never a rewrite.
- A clash on an entry this branch did not add (it came from a parent epic) is the parent's
  to fix: report it, and don't renumber it here.
- `no common history` warnings mean a shallow clone: `git fetch --unshallow` and check
  again before trusting `ok`.
- No `docs.numbered`: the script says `skipped` and nothing else applies.

## Decision pages

With `config.docs.decisions`, each decision has a page of its own, `<dir>/<number>-<short-name>.md`,
and the index only points to it. A search in one long log returns whole entries, old rules beside the
ones that replaced them; a page says at its top what holds today. This holds for any session that
records a decision, in `build` or not. (ADRs keep the repo's own rule for them.)

```markdown
# Decision 12: How long a session lasts

- **Status:** In force
- **Decided:** 2026-01-31, by the product owner
- **Covers:** requirement ids, tickets

## The rule now

What to follow today, in about 60 words, complete enough to act on.

## Details and reasons

Why, known limits, options not taken. Leave the heading out when there is nothing more to say.

## History

No changes since it was decided.
```

- **Reading one.** Find it through the index or by its number, open that page only, and follow
  **The rule now**. Before changing what a decision covers, read its details and known limits too.
- **A new decision** takes its number from `doc_numbers.py next`, a page, and one row in the index:
  the number, the title, the status with one line, and the link.
- **A decision that changes is updated in place,** never by a new entry that contradicts it. Rewrite
  the rule, correct the details, and move the wording it replaced to **History** with the date, who
  decided and why. History only grows. Update the index row if its line is no longer true. Take a new
  number only for a new subject; when that changes an older decision too, update the older page in
  the same change.
- **Statuses:** `In force`, `Open`, `Deferred`, `Deferred by decision N`, `Replaced by decision N`,
  `Replaced in part by decision N` (or `decisions N and M`). A replaced page still gives the rule
  that holds now.
- **Checking.** `python3 <skill>/scripts/decision_pages.py check` runs beside `doc_numbers.py check`,
  before the commit in `pr` and before any merge. It fails on a page without its parts, a page or
  row without the other, a changed rule with nothing new in History, lost history, a removed page,
  and a new or changed rule over `max_rule_words`. It cannot tell whether a rule is **right**: compare
  the rule with the page's details and the owner's own words, and the review reads it as it reads code.
- No `docs.decisions`: the script says `skipped` and nothing else applies.
