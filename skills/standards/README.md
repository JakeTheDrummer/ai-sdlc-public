# `/standards` — check code against the repo's rules, and fix it

Reads a repo's written rules and runs its check commands, then reports what breaks them or
fixes it one batch at a time.

## Usage

```
/standards                      check the current change; changes nothing
/standards check <path|module|rule|all>
/standards fix <path|module|rule>
```

## How it works

1. `.claude/standards.config.json` names the rules document, an optional list of known
   breaks, and the commands that enforce some rules
   ([schema](reference/config.md)). Commit it.
2. `check` runs the matching commands, judges the remaining rules by reading, and says
   whether each finding is new or was already there.
3. `fix` takes one module or rule, moves and renames without changing behaviour, verifies,
   and stops before committing. Exemptions always need your approval.

## With `/implement`

When a repo has the config, `/implement` makes the planner and implementer follow the
rules, and runs `check` on the change before its code review.

## Requirements

`git`, plus whatever the repo's check commands need.
