# Reference: `.claude/implement.config.json`

Read this only when the config is missing or a field is unclear.

```json
{
  "repo": "OWNER/NAME",
  "owner": "OWNER",
  "default_branch": "main",
  "branch_key": "short-key-used-in-branch-names",
  "project_number": 3,
  "select_fields": [
    { "name": "Area", "options": ["area-one", "area-two"] }
  ],
  "labels": [],
  "iteration": null,
  "monorepo_paths": ["src/one", "src/two"],
  "merge_method": "merge",
  "open_editor": false,
  "explainer": "auto",
  "ticket_page": "off",
  "humanize_skill": null,
  "docs": {
    "auto_update": false,
    "files": [
      { "path": "docs/ARCHITECTURE.md", "purpose": "system architecture, tech stack, data flow" }
    ],
    "numbered": [
      { "path": "docs/DECISIONS.md", "patterns": ["^\\| (\\d+) \\|", "^(\\d+)\\. "] }
    ],
    "decisions": { "index": "docs/DECISIONS.md", "dir": "docs/decisions", "max_rule_words": 120 }
  }
}
```

- `repo` — the hard guard: must exactly equal `gh repo view`'s `nameWithOwner`.
- `project_number` — `null` to discover (asking if the owner has several boards), then offer
  to write it back.
- `select_fields` — a **list** of the board's single-select fields to set on new issues
  (a board may have several axes, e.g. `Feature` and `Aspect`). Names match the board
  case-insensitively; options are for reference and are checked against the board at
  runtime. `[]` to set none.
- `labels` / `iteration` — `[]` / `null` when the board doesn't use them. `iteration` is an
  iteration title, or `@current` for whichever iteration covers today.
- `monorepo_paths` — where planning grounds itself in code.
- `merge_method` — optional; `merge`, `squash` or `rebase`, for every merge this skill does
  (a lane's auto-merge included). Unset: the one method the repository allows, else `merge`
  (`reference/pr.md`, "Merge method").
- `open_editor` — optional; whether `build` opens Visual Studio Code on a worktree it works
  in: `false` (the default: never, and nothing is asked), `true` (always, without asking), or
  `"ask"` (ask once per build; a lane treats it as `false`).
- `explainer` — optional; when a round of questions also gets an explainer page
  (`reference/questions.md`, "The explainer page"): `auto` (the default: architecture,
  data, security, visible behaviour and long or code-bound questions), `always` (every round,
  whoever raises it), or `off`. `questions.py render --as ask|form` reads it (from the
  current folder upwards) and refuses a round whose page is due and not linked.
- `ticket_page` — optional; `on` gives each ticket a private page saying what it delivers and
  how it is understood, made when the ticket is picked and re-made at each stage
  (`reference/ticket-page.md`); `off` (the default) makes none.
- `humanize_skill` — optional, with `ticket_page: on`; a skill that rewrites text so it reads
  as a person wrote it (e.g. `humanizer:humanizer`). The ticket page's own words are passed
  through it once per approved brief, in a subagent (`reference/ticket-page.md`, "Plain
  words"). `null` (the default): the page shows the brief's words as written.
- `docs` — optional; standing docs `build` keeps current (`reference/docs.md`).
  `docs.numbered` (optional) lists the docs whose entries carry hand-written numbers, such as a
  decision log: each `path` with `patterns`, regular expressions matched per line whose first
  group is the number (one sequence per file, shared by all its patterns). `doc_numbers.py` keeps
  those numbers unique across branches (`reference/docs.md`, "Numbered entries"). Leave it out
  when no doc is numbered.
  `docs.decisions` (optional) keeps a page for each decision in `dir`, with a row for each in
  `index`; `max_rule_words` (120 if unset) limits a new or changed rule. `decision_pages.py` checks
  them (`reference/docs.md`, "Decision pages"). List `index` in `docs.numbered` as well, so the numbers
  stay unique. Leave it out when decisions are not kept as pages.
- `metrics` — optional; regular expressions added to the defaults that count code-quality
  signals (`reference/metrics.md`): `suppression_patterns`, `todo_patterns`, `test_patterns`
  (counted in each slice's added lines) and `warning_patterns`, `runtime_error_patterns`
  (counted in saved check output by `run.sh scan`). Leave it out to use the defaults.

Code rules are configured apart, in `.claude/standards.config.json` (the `standards`
skill's `reference/config.md`). When it exists, `build` checks each change against them
before code review.

**Scaffolding:** if the file is missing, ask the user for each field (repo, branch key,
which single-select fields the board has and their options, iteration, labels, standing
docs) and confirm the file before writing it. Never invent values for a board or doc set
you haven't seen; `gh-project.sh fields` shows a board's real fields.
