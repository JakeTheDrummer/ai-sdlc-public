# The log's shape (`entries.json`)

```json
{
  "product": "Example app",
  "repo": "owner/name",
  "updated": "2026-12-03T12:00:00Z",
  "chapters": [
    {
      "id": "2026-12-03-epic-500",
      "kind": "epic",
      "title": "Customers can export their invoices",
      "period": { "from": "2026-11-20", "to": "2026-12-03" },
      "built": "Two to four sentences: what a person can now do, from the issues and PRs.",
      "how": [
        "Five slices, each its own PR, planned up front and built in two lanes.",
        "Exports use the existing job queue; no new service."
      ],
      "decisions": [
        { "id": "D-503-1", "by": "owner", "text": "A cancelled invoice is still exported, marked as cancelled." }
      ],
      "metrics": {
        "slices": 5, "prs": 5, "cost_usd": 41.2, "elapsed_days": 13, "owner_turns": 9,
        "agent_decisions": 12, "owner_decisions": 3, "review_bugs": 2,
        "suppressions_added": 0, "tests_added": 44, "test_line_share": 0.38,
        "warnings_new": null, "runtime_errors": null, "first_pass_rate": 0.8
      },
      "images": [
        { "src": "img/2026-12-03-epic-500/01-invoice-list-dark.png", "caption": "The invoice list, dark theme" }
      ],
      "features": [],
      "issues": [500, 501, 502, 503, 504, 505],
      "links": [
        { "label": "#500 Invoice export", "url": "https://github.com/owner/name/issues/500" },
        { "label": "PR #512", "url": "https://github.com/owner/name/pull/512" }
      ]
    }
  ]
}
```

- `kind`: `goal`, `epic`, `ui` or `quality`. A `goal` chapter also has `"goal_uid"`, the
  goal's permanent id (the deliver skill's `reference/goals.md`), so its history can be
  joined to it; older chapters without it are matched by label.
- `metrics`: copied from `gather.py`'s `totals`; `null` where nothing was recorded (older
  slices), never 0 in its place. `cost_usd` is the API-equivalent estimate.
- `images[].src`: a path inside the artifact, always under `img/<chapter id>/`. Up to 6.
  For a `quality` chapter, `before` / `after` figures go in `how` and `features`, and
  pictures only if something visible changed.
- `features`: for chapters with nothing visual, the delivered capabilities as short phrases.
- `issues`: every issue the chapter covers, so `propose` never covers them twice.
- Text is plain (no HTML, no Markdown); the page shows it as text.
