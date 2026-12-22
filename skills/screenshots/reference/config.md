# Reference: `.claude/screenshots.config.json`

Optional. Without it `/screenshots` still captures and posts; with it the pictures are taken
the same way every time, and `/implement` takes them for each UI change. Every field is
optional.

```json
{
  "paths": ["app/src/**"],
  "command": "npm run screenshots -- {names}",
  "specs": "e2e/shots",
  "output": "e2e/screenshots",
  "text": "screenshots.md",
  "designs": "https://www.figma.com/design/<file>",
  "guide": "docs/DEVELOPMENT.md"
}
```

- `paths` — globs; a change outside all of them cannot be seen and is not photographed.
- `command` — takes the pictures; `{names}` is the chosen specs, comma-separated. It starts
  what it needs, uses made-up data only, and stops it all again.
- `specs` — where the screenshot specs are, one for each area, named as `{names}` uses.
- `output` — where `command` leaves the pictures and the text file. Git-ignored.
- `text` — the Markdown file in `output` that is posted. It refers to each picture as
  `./<file>`.
- `designs` — where the designs are, if there are any: a design tool's link, a folder of
  images or source files, a document. Leave it out when there are none; nothing is compared.
- `guide` — the repo's own document: how to write a spec and run the command, how to open
  a design and match it to a screen, what is never photographed.

## A good capture command

The skill needs none, but a repo that wants repeatable pictures writes one that:

- runs only the named specs, and refuses when none is named;
- photographs the widths and colour modes the product supports;
- puts each picture beside its design, where there are designs it can draw;
- empties `output` first, so an old picture is never posted.

**Scaffolding:** after a capture without a config, offer once to write this file from what
worked; confirm it with the user before writing. Building a capture command is work of its
own, not part of a scaffold.
