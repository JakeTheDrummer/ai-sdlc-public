# `/pm` — requirements → sized, ordered ticket breakdown

A Claude Code skill that turns a set of confirmed requirements (typically a
`/product-design` design document, but any requirements doc, GitHub issue, or pasted list
works) into a parent feature ticket plus a set of child tickets — each sized, prioritized,
dependency-ordered, and carrying its own acceptance criteria.

Pure planning output. `/pm` never creates GitHub issues, moves board items, or touches git —
that's `/implement`'s job. Keeping the two separate means a ticket breakdown can be reviewed
and revised cheaply before anything becomes a real, visible issue.

## Usage

```
/pm docs/design/2026-01-31-invoice-export.md      # from a design doc
/pm #142                                          # from an existing GitHub issue
/pm                                                # pasted/in-conversation requirements
```

Most often invoked automatically by `/product-design` at the end of a design session — it
hands `/pm` the approved design doc and the numbered requirements it contains.

## What it does

1. Loads requirements from whatever source was given (file, issue, pasted text, or
   conversation context) and numbers them if they aren't already.
2. If run inside a repo with `.claude/implement.config.json`, reads it (read-only) to align
   sizing scale and classification fields to the board's real vocabulary instead of
   inventing its own.
3. Defines one parent feature ticket (summary, scope, explicit out-of-scope).
4. Breaks functional requirements — and any non-functional requirement that needs standalone
   work — into child tickets, each with size, priority (P0-P3), dependency order, and
   testable acceptance criteria referencing the requirement ids it satisfies.
5. Presents the full breakdown for review and iterates until it fits.

## Output

A Markdown breakdown structured so `/implement prepare` can turn each ticket section
directly into a GitHub issue body without reinterpretation — parent first, then children in
dependency order, each noting what it depends on.

## Requirements

- None — works standalone from any requirements source.
- `.claude/implement.config.json` in the current repo is optional but improves alignment
  (sizing scale, classification fields) with that repo's actual board.

## Layout

```
pm/
├── SKILL.md   # load input, parent ticket, child breakdown, output format
└── README.md  # this file
```
