# /screenshots

Takes screenshots of the parts of an app that a change or an issue concerns, and attaches
them to a GitHub pull request or issue.

| Command | What it does |
| --- | --- |
| `/screenshots` | `capture`: choose the areas, take the pictures, compare them with a design where there is one, and write the text to post. Posts nothing |
| `/screenshots post` | Attach the pictures (or images you give it) to a pull request or issue as a comment (`gh ... comment --attach`), after asking |

- **Works in any repo.** It uses the repo's capture command if
  [`.claude/screenshots.config.json`](reference/config.md) names one, otherwise the
  project's own tools or a one-off capture of a local app. It brings no capture tool of its
  own, and asks before installing one.
- **Designs are optional**, and can be anything: Figma, Claude Design or a drawing.
- **Needs** gh 2.99.0 or later to post.
- **With `/implement`:** in repos with the config, `build` captures before its review gate
  and `pr` posts after opening the pull request.
- **Where the pictures live:** GitHub attachments, so nothing is committed. On a private
  repository only people with access to it can view them; on a public one they are public.
