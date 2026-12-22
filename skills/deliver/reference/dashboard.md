# The metrics dashboard (one per repo)

A private Claude artifact made from the **Dashboard (Data)** artifact type. Its page is
`<skill>/dashboard/index.html` (kept in this skill, with no data of any project); its data
is the files `usage.py rollup --repo <repo>` writes, attached as file sources. Every figure
can be traced to its row in Sources. **Each repo has its own dashboard**, created by that
repo's first `/deliver dashboard`; a new repo starts empty and fills as its runs report.

Per-repo files, under `<root>` (`run.sh root`):

```
<root>/dashboard.json         {"slug": "<uuid>", "url": "https://claude.ai/artifact/…"}
<root>/dashboard/             the latest rollup (slices, director, decisions, events, goals, lanes, images)
<root>/dashboard-assets.tsv   sha256 <tab> uploaded url <tab> file — pictures already uploaded
```

Bridge reads `dashboard.json` at this path.

Needs the Claude artifacts tools in the session; without them, run step 1 anyway (the rollup
files are still written), say the dashboard was not refreshed, `clean` (step 7) and carry on.

## Refresh (`/deliver dashboard`, and each tick that changed something)

One command does the mechanical part; only the artifact calls are left.

1. From the repo's checkout:
   `python <skill>/scripts/dashboard.py refresh --repo <repo> [--checks-passed <goal>=<k>]`.
   It writes `goals.csv` from the goals (`<root>/goals/goals.yaml`; below), collects this session's own usage ("The
   director's own usage"), rolls up into `<root>/dashboard`, runs the ledger audit, picks the
   pictures (at most 2 per slice for the 60 newest slices with any), writes `images-up.csv`
   from `dashboard-assets.tsv`, and stages everything where the session may upload from (the
   repo's `.claude/ai-sdlc-staging/`, kept out of git; or under `AI_SDLC_STAGING`). It prints
   the files to upload, `page_version` and `updated.at`. Needs Python 3.9+; without it there is
   no rollup, so say the dashboard was not refreshed.
2. **Missing rows.** The audit lists run folders with no ledger row and the command that
   recovers each; tell the owner in one line, and run the recovery only on their yes (it
   writes the ledger).
3. **New pictures,** only when it printed some: `upload_asset` them (up to 10 a call), then
   `python <skill>/scripts/dashboard.py pictures --repo <repo> <file name>=<url> …`, which adds
   them to `dashboard-assets.tsv`, rewrites `images-up.csv` and stages again.
4. Upload the printed data files (`slices.csv`, `director.csv`, `decisions.csv`, `goals.csv`,
   `lanes.csv`, `images-up.csv`; one `upload_asset` call). When an upload is refused from the
   staged folder, copy the files to the session's own scratch folder and upload from that.
5. Read each `datasets/<id>` (`slices`, `director`, `decisions`, `goals`, `lanes`, `images`) for its version,
   then one `db_write` with an `update` per dataset: `source.url` = the new asset's url, and
   `updated` = `{"at": "<the printed updated.at>", "by": "usage.py rollup (ai-sdlc)"}`. A
   dataset that does not exist yet (`images` or `director` on a dashboard made before it
   existed) is created as in "Create" step 3, **before** the page is written: page 2.10.0 and
   later read `director`.
6. **The page, only when it changed.** Compare the printed `page_version` with `page_version`
   in `dash/meta` (a small document); never read the page file to find it. It is the page's
   version plus a hash of its text, so a page changed without a new version is still written. Equal → leave the
   page alone. Different or missing → write the page (see "Writing the page") and set
   `page_version` in `dash/meta`.
7. `python <skill>/scripts/dashboard.py clean --repo <repo>`. Read
   `data/users/<db_whoami id>/check` and `runs`; report a failure in one line. Nobody has it
   open → say its check has not run.

**A goal's check counts.** `checks_total` is the number of `done_when` entries;
`checks_met` counts the `#<n> closed` ones whose issue is closed (read with `gh`) plus, with
`--checks-passed <goal>=<k>`, the `check:` entries you ran and saw pass (`loop.md`, "Goal
done?"; the script never runs them). A `done` goal has all of them. `updated` moves only when
the row changes. Each row also counts the goal's own lanes by status (`lanes_running`,
`lanes_parked`, `lanes_waiting`, `lanes_done`, from `state.py`'s lanes), so goals delivered
side by side each show their progress; the page's Goals table shows them, and its Lanes
table each lane's goal, with the issue number linked to its ticket page where one is
published (`lanes.csv`'s `page`).

## Writing the page

The Data type keeps its page in the artifact's database (`files/index.html`), so the page's
text has to go into one `db_write`: there is no upload-from-file route for it. To keep that
rare and safe:

- write it only when the skill's page version changed (Refresh step 6), so a repo pays for it
  once per ai-sdlc release, not once per refresh;
- copy it from `<skill>/dashboard/index.html` exactly (read the file, then write its text as
  is), in its own `db_write`, with `dash/meta`'s `page_version` updated in the same batch;
- then read `check`: a mistyped page shows up there as a script error.

## Create (no `<root>/dashboard.json`, or the artifact is gone)

1. `create_from_type` with the Data type and the title "<repo name> delivery dashboard";
   read the type's instructions it returns (they win over this file where they differ).
2. Refresh steps 1–4 (roll up, stage, upload).
3. One `db_write` batch: `dash/meta` (`{"title": "<repo name> delivery dashboard",
   "page_version": "<the page's version>"}`),
   `datasets/slices|director|decisions|goals|lanes|images` (`source: {kind: "file", url, name,
   format: "csv"}`, a title and one-sentence description each, `updated`), and
   `files/index.html` with the text of `<skill>/dashboard/index.html`.
4. Write `<root>/dashboard.json`, read `check`, and give the owner the link. It is private;
   the owner shares it if they want to.

**Starting from history.** A repo with slices collected before this version can fill in
links, titles, summaries, added-line metrics and kept pictures first:
`REPO=<repo> bash <implement>/scripts/run.sh usage enrich --repo <repo>` (from the repo's
checkout; it never changes costs). Ask the owner before running it: it reads every slice's
PR from GitHub.

## The director's own usage

The `/deliver` session is not a slice: it plans, dispatches and reads lane state across many
slices, and in a long session its context, re-read on every call, makes it one of the
largest costs. So it is measured on its own and never mixed into slices or their medians.
Every main-session call of a registered session counts as director cost, whatever it was for:
the figure reads token metadata, which cannot tell design from directing. That is why a
director session does delivery work only (`SKILL.md`, "Delivery work only"). The refresh
registers the session that runs it, as Step 0 does, so `/deliver dashboard` in a design or
skill session makes that whole session director cost. A session that built a slice (it has
marks in a run folder) and was never registered is left alone: its calls belong to the slice.

- Step 0 registers the session (`run.sh director-session <goal>`, `<root>/deliver/director-sessions.tsv`);
  from then on `usage collect` and `backfill` leave its main-session calls out of every slice.
- `run.sh usage director --repo <repo>` (the refresh runs it) writes one row per session and UTC day (`kind:
  director`, tagged with the goal) to `<root>/director.csv` and `<IMPLEMENT_HOME>/director-all.csv`:
  calls, tokens, cost, median/largest/latest context per call, and subagent calls that name no
  issue (a subagent that names one, such as a launch planner, belongs to that slice).
  Re-running replaces the rows; it reads only token metadata, as `collect` does.
- **Backfill** an earlier director session from its transcript (ask the owner first; it writes
  the ledger): `run.sh usage director --repo <repo> --transcript <~/.claude/projects/…/<session id>.jsonl> --goal <id>`.
- The rollup writes them to `director.csv`, the `director` dataset. The page's headline splits
  the total into lanes and director, and has a Director card and section.

## Changing the page

Edit `<skill>/dashboard/index.html` in ai-sdlc and raise its
`<meta name="ai-sdlc-dashboard-page" content="…">` version (the hash catches a forgotten one); each repo's next refresh writes
it (Refresh step 6).
The page follows the Data type's one-writer rule: words in the HTML, numbers drawn into
`data-draw` elements, every figure marked with `data-source`/`data-field`, links only to
`https://` addresses, pictures only from uploaded assets (`/_blob/…`).
