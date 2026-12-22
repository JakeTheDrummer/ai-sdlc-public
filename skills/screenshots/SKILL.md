---
name: screenshots
description: Use to take screenshots of parts of an app and attach them to a GitHub pull request or issue - evidence of a UI change a person can see (screens, components, styles, navigation, on-screen words), pictures of a bug, or images the user already has. Compares them with a design only where the project or the conversation points to one (Figma, Claude Design, an image file, a sketch). Works in any repo; `.claude/screenshots.config.json` is optional. Sub-commands - capture (default, posts nothing) and post. Not for debugging in a browser, for pixel-diff regression tests, or for designing screens (use /ui-design).
---

# /screenshots — show what the app looks like, on the pull request or issue

Works in any repo. A repo can say how its app is photographed; without that, use what the
project already has. `/implement` runs `capture` before its review gate and `post` once the
pull request is open, in repos with the config.

## Step 0 — what the repo says (every invocation)

Read `.claude/screenshots.config.json` at the repo root if there is one (schema in
`reference/config.md`), then the document its `guide` names. No config is fine: carry on,
and after a successful capture offer, once, to record how it was done.

## capture — the default; posts nothing

1. **What is being shown?** A change: list what differs from the default branch (committed,
   staged, unstaged and untracked). Nothing a person could see changed (a store, a type, a
   test; or nothing matches `paths`) → say so in one line, with the reason, and stop. A bug
   or a request: the areas the user or the issue names.
2. **Choose the areas: only what is touched.** One shot per screen or component the change
   or issue concerns, in the state it concerns. Never a tour of the app, never an
   unaffected neighbour "for context". Where only part of a screen matters, crop to it.
3. **Is there a design?** Only if something says so: the config's `designs`, the issue or
   pull request, the repo's documents, or the user. It can be anything that shows the
   intent: a Figma frame, a Claude Design board, an exported or hand-drawn image, a sketch
   in the issue. None → no comparison; never invent one or treat its absence as a fault.
4. **Take the pictures**, the first of these that applies:
   - **The repo's `command`**, with `{names}` replaced by the chosen specs,
     comma-separated, after reusing or adding the specs in `specs` as the guide says.
   - **The project's own tool**: its screenshot, end-to-end or story tooling.
   - **A one-off capture** of a locally running app with made-up data, with Playwright if
     the project has it (`npx playwright screenshot --viewport-size=390,844
     --color-scheme=dark <url> <file>`). Nothing is added to the repo.
   - **None of these**: ask before installing anything, or ask the user for the pictures.

   Without a config, put them in a new folder outside the repo, at the widths and colour
   modes the project supports (a phone and a desktop width when it doesn't say). A state
   waits for something visible that proves it; one that cannot be reached is reported, not
   faked. A capture that builds or starts an app is a heavy job: run it as the repo or
   machine runs heavy jobs, and stop whatever you started.
5. **Look at every picture.** A blank, half-loaded or wrong state is a failed shot: take it
   again.
6. **Compare with the design, only where there is one** (step 3). Get it as a picture the
   way its source allows (a design tool's connector, its source files or page, the image
   itself); if you cannot, say so and ask for an export. Save it as its own file named after
   the app picture with `-design` before the extension (`home-dark-390-design.png`), also
   when you set it beside the app picture: run records and dashboards keep pictures of what
   was built and leave files so named out, and a ticket page (the `implement` skill's
   `reference/ticket-page.md`) shows each one beside its app picture. List the differences: layout,
   spacing, order, colour, type, icons, words, missing or extra elements. A rough sketch
   fixes content and layout, not colour or type. Sample data is expected to differ. Each
   real difference is one of:
   - **fix** — the app is wrong: fix it, or hand it to whoever is building, and capture again;
   - **design** — the app is right and the design is behind: update the design as the repo's
     rules say;
   - **keep** — differs for a stated reason (a part not built yet, a platform limit).

   Unsure which → ask the user. Never call it a match for a picture you did not look at.
7. **Write the text file** (`text`, or `screenshots.md` beside the pictures): each picture
   as `![what it shows](./<file>)`, the differences where there was a design (one line
   each, or "None seen"), and what was not photographed and why. A repo's command may have
   written it already: fill in its placeholder.
8. **Report**: the pictures' folder, the areas shot and any differences.

## post — attach to a pull request or an issue

1. The pictures are from `capture`, or files the user gives you (look at them first, and
   write the text file for them). Evidence of a change must show the **current code**:
   capture again if anything visible changed since. Needs gh 2.99.0 or later
   (`gh --version`) and write access to the repository.
2. Posting publishes the pictures: **ask first**, naming the pull request or issue and the
   files, unless the user's request or approval already named them.
3. From the pictures' folder, so the relative links resolve (`pr` or `issue`):
   ```sh
   gh pr comment <number> --body-file <text> --attach <picture> --attach <picture> ...
   gh issue comment <number> --body-file <text> --attach <picture> ...
   ```
   Add `--repo <owner/name>` when the folder is outside the repo. At most 50 files a
   command, 10 MB each. To replace your own earlier screenshots comment, add
   `--edit-last --create-if-none`.
4. Read the comment back and confirm the pictures are shown, not local paths
   (`gh pr view <number> --comments`, or `gh issue view`). Report the link.

## Rules

- **Check every picture before posting** for personal data, secrets and other people's
  content; any → do not post it. Capture with made-up data: never a live environment or a
  real account, and not the user's own browser or desktop unless they ask for that.
- On a public repository the pictures are public; say so when asking.
- Never commit the pictures.
- `capture` changes nothing in the repo but a configured repo's specs and `output` (a
  `fix` is part of the change being built, not of this skill).
