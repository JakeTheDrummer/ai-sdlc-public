# Reference: `.claude/standards.config.json`

Read this only when the config is missing or a field is unclear.

```json
{
  "rules": "docs/CODE-STYLE.md",
  "violations": "docs/code-style-violations.md",
  "checks": [
    {
      "name": "Naming",
      "paths": ["src/**/*.cs"],
      "run": "dotnet format style App.slnx --verify-no-changes --severity info --diagnostics IDE1006",
      "run_files": "dotnet format style App.slnx --verify-no-changes --severity info --diagnostics IDE1006 --include {files}",
      "covers": ["naming-fields"],
      "dir": "."
    }
  ]
}
```

| Field | Meaning |
| --- | --- |
| `rules` | The rules document. Required |
| `violations` | A list of the breaks already known, if the repo keeps one. Optional |
| `checks` | Commands that enforce some of the rules. May be empty: every rule is then judged by reading |
| `checks[].name` | Shown in reports |
| `checks[].paths` | Globs from the repo root; the check runs when a file in scope matches one |
| `checks[].run` | The command over everything. Exit code 0 means passed |
| `checks[].run_files` | Optional narrower command; `{files}` becomes the matching files, space-separated, relative to the repo root |
| `checks[].covers` | Rule ids this check decides completely, so they are not also judged by reading. Omit when it covers only part of a rule |
| `checks[].dir` | Working directory, relative to the repo root. Default: the root |

Commands come from the repo's own tooling. A check should change nothing (a verify or
dry-run mode), so `check` can run it safely.

**Scaffolding:** if the file is missing, find the repo's rules document and its lint,
format and architecture-test commands, show the user the proposed file, and write it only
when they agree. If the repo has no written rules, say so and stop: writing them is a
separate task.
