# Reference: the repo's GitHub Project (Projects v2)

Everything here is driven by the repo's own config (`owner`, `project_number`,
`select_fields`, `labels`, `iteration`). Never use a value from another repo's config.

## Tools, in order

1. **GitHub MCP project/issue tools**, if the session has them (discover names at runtime).
2. **`<skill>/scripts/gh-project.sh`** on the `gh` path. Needs only `gh` (no `jq`). Always
   export `OWNER`, `PROJECT_NUMBER` and `CACHE=<root>/board.tsv`; the script has no
   defaults, on purpose.
3. Raw `gh project …` / `gh api graphql` if the script misbehaves.

`gh` needs the `project` scope; on a scope error tell the user to run
`gh auth refresh -s project,read:project` and stop.

## Commands

| Need | Command |
| --- | --- |
| Find the board (only when `project_number` is null) | `gh-project.sh discover` → ask the user if there are several; never auto-pick; offer to write the number back |
| Field and option ids, Status names, iterations | `gh-project.sh fields` (refreshes the cache; marks the `@current` iteration) |
| Add an issue | `gh-project.sh add <issue-url>` → item id (safe if already present) |
| Item for an existing issue | `REPO=<config.repo> gh-project.sh item-for-issue <n>` |
| Set a field | `gh-project.sh set <item> <field> <value>` — single-select (exact, case-insensitive option name), iteration (title or `@current`), number, text |

Run a group of mutations in one Bash call so the board is read once.

## Notes

- `config.labels` are usually **issue labels**, not a board field: set them with
  `gh issue edit <n> --add-label …` (or `--label` on create).
- Ids are stable within a project but change if a field is recreated. If `set` reports a
  missing field or option, run `fields` (refreshes the cache) and retry once.
- Status names differ per board ("In progress", "Doing"…): read them from `fields`.
- Only `add` and `set` change anything; confirm with the user before them.
