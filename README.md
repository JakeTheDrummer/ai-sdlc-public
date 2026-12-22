# ai-sdlc

Skills and agents for [Claude Code](https://claude.com/claude-code) that take software work from
an idea to a merged pull request. You make the product decisions and approve each stage; the
agents plan, build, check and review. Everything is configured per repository, so nothing here
is tied to one product or tech stack.

## Start here

You don't need all of it. `/implement` is the core and is useful by itself: it takes one GitHub
issue to one pull request and stops for your approval at each stage. Add the others when you
want them, and leave `/deliver` (several agents working in parallel) until `/implement` runs
smoothly in your repository.

**What you need**

- Claude Code, on a plan or API account that can use Opus and Sonnet. The planner runs on Opus
  and the other agents mostly on Sonnet, so a ticket uses noticeably more than a single chat.
- A repository on GitHub, and a [GitHub Project](https://docs.github.com/en/issues/planning-and-tracking-with-projects)
  board for it. Other hosts and issue trackers aren't supported.
- `git`, `bash` (Git Bash on Windows) and the [GitHub CLI](https://cli.github.com/), signed in
  with access to your boards:

  ```bash
  gh auth login
  gh auth refresh -s project,read:project
  ```

- Python 3.9 or later, for the plan pages, the usage figures, `/deliver` and `/harness`.

**Your first ticket**

1. [Install](#install) the skills and start a new Claude Code session in your repository.
2. If the repository has no board, create one:
   `gh project create --owner "@me" --title "My project"`. Its number is in the URL.
3. Add `.claude/implement.config.json` and commit it, or run `/implement` and let it ask you for
   each value. This is enough to begin with:

   ```json
   {
     "repo": "your-name/your-repo",
     "owner": "your-name",
     "default_branch": "main",
     "branch_key": "app",
     "project_number": 1,
     "select_fields": [],
     "labels": [],
     "iteration": null
   }
   ```

   Every field is explained in [config.md](skills/implement/reference/config.md).
4. Pick a small, well-described issue and run `/implement #123`. With only an idea, write a few
   lines in a file and run `/implement prepare idea.md` to turn it into an issue first.
5. Read the plan it shows you, approve it, and it builds the change and opens the pull request.

It publishes each plan as a private Claude artifact, so you can read the whole plan before
approving it. In a session without artifacts it tells you so and asks without the page.

**Running agents unattended.** `/deliver` starts sessions that work without asking at each
stage, and can merge low-risk changes by itself if you allow it. Read
[adopting /deliver](docs/adopting-deliver.md) first, begin with one lane, and keep
`auto_merge.enabled: false` until you trust the results. It works best in the Claude desktop
app; in a terminal you start each session with the command it gives you.

## The skills

| Skill | What it does |
| --- | --- |
| [`/implement`](skills/implement/README.md) | Takes a GitHub issue (or a Markdown brief) to a pull request: issue, plan, build, PR, with a confirmation gate at each stage, a planner and an implementer agent, and a shared run context so multi-agent runs don't re-read the same things. A round of questions that needs more than four lines (or every round, with `explainer: always`) gets an explainer page, published before the owner is asked: diagrams, screenshots and code, in the project's own theme. With `ticket_page: on`, each ticket also gets a private page saying what it delivers and how it is understood, with its design, the plan's flow, architecture or database diagrams and the build beside its design, republished at each stage so it can be followed without opening GitHub (its own words optionally passed through a skill such as `humanizer:humanizer`). |
| [`/standards`](skills/standards/README.md) | Checks code against a repo's written naming, folder and style rules and fixes it one batch at a time. `/implement` runs its check before code review. |
| [`/screenshots`](skills/screenshots/README.md) | Photographs only the areas a change or issue concerns, compares them with a design where there is one, and attaches them to the pull request or issue. `/implement` runs it in repos with its config. |
| [`/product-design`](skills/product-design/README.md) | Takes an idea from vague to an approved design document: vision, mockup, requirements, a feasibility check, then hands it to `/deliver goal`. Its constitution stage writes the product's decision rights (`autonomy.yaml`). |
| [`/ui-design`](skills/ui-design/README.md) | A design session you talk to: draws the screens a ticket needs, iterates until you approve, then records them in the repo and on the tickets for agents to build from. `/deliver` offers one instead of drawing itself. |
| [`/pm`](skills/pm/README.md) | Breaks requirements into a parent ticket and sized, prioritised, dependency-ordered children with machine-readable `Part of` / `Depends on` lines; `/implement prepare --breakdown` raises them all in one pass. |
| [`/harness`](skills/harness/README.md) | Lets several lanes build and test one repo at once: a slot per worktree (ports, database, prefixes, test users), heavy jobs sharing a CPU and memory budget, and a daily scheduled CI run. |
| [`/devlog`](skills/devlog/README.md) | A visual development log per product: a chapter at each milestone (goal or epic done, UI delivered, significant quality work) showing what was built, how, what it cost and screenshots. Proposed by `/deliver`, `/implement` and `/standards`; published only with your approval. |
| [`/deliver`](skills/deliver/README.md) | The one way into planning (`/deliver goal` turns what you want, or a design document, into goals grounded in tickets) and the director: picks ready tickets on the shortest path to the top goal, runs them as parallel unattended `/implement --lane` sessions, collects what only you can decide into one inbox, re-plans on a pivot, and keeps a metrics dashboard. With one ticket at a time, `/deliver next` builds the next ticket on the goal's path in the current session, with no director. Several active goals run side by side, each with its own lanes and, if pinned, its own harness slots. |

The design behind `/deliver`, `/harness` and lane mode is in
[docs/agentic-delivery.md](docs/agentic-delivery.md). Some files mention **Bridge**, a separate
companion app that displays the run files. It isn't included, and nothing here needs it.

## Install

### Option A — install script (recommended)

```bash
git clone https://github.com/JakeTheDrummer/ai-sdlc-public.git
```

```bash
cd ai-sdlc-public && bash install.sh
```

This copies each skill to `~/.claude/skills/<name>/` and each agent to `~/.claude/agents/`
(or under `$CLAUDE_CONFIG_DIR` if you set it), so the skills keep their plain names
(`/implement`). Start a new Claude Code session afterwards so the agents are loaded.

- **Update:** `git pull && bash install.sh`.
- **Develop the skills:** `bash install.sh --link` links the skill folders to this checkout
  (a directory junction on Windows, a symlink elsewhere), so edits apply on the next
  invocation. Agents are always copied: re-run the script after changing one.
- **Remove:** `bash install.sh --uninstall`. Only what the script installed is removed.
- **Preview:** add `--dry-run`. Install one skill: `bash install.sh implement`.

If a skill or agent of the same name already exists and wasn't installed by this script,
it is moved to `~/.claude/backups/ai-sdlc/` first, never overwritten.

### Option B — Claude Code plugin

The repository is also a plugin marketplace. In Claude Code:

```
/plugin marketplace add JakeTheDrummer/ai-sdlc-public
/plugin install ai-sdlc@ai-sdlc
```

Plugin skills and agents are namespaced: the skill is `/ai-sdlc:implement` and the agents
are `ai-sdlc:implement-planner`, `ai-sdlc:implement-implementer`, `ai-sdlc:implement-gatekeeper`, `ai-sdlc:implement-risk`, `ai-sdlc:implement-quality`, `ai-sdlc:implement-second-review`, `ai-sdlc:implement-review`, `ai-sdlc:implement-standards`, `ai-sdlc:implement-screenshots` and `ai-sdlc:implement-hand-check` (the skill looks for
both forms). Use one option, not both, or you will have two copies of each skill.

## Where things are kept

Each run's plan, decisions and logs live in `~/.claude/implement/<owner>/<repo>/`, outside your
repository; see [the shared run context](skills/implement/README.md#the-shared-run-context).
Your repository only holds the configuration files you commit.

## Repository layout

```
.claude-plugin/     plugin and marketplace manifests (option B)
skills/<name>/      one folder per skill: SKILL.md, reference/, scripts/ (and templates/, dashboard/)
agents/             sub-agent definitions the skills spawn
docs/               the design, and how to adopt /deliver
install.sh          installer (option A)
```

## Adding a skill

1. Create `skills/<name>/SKILL.md` with `name` and `description` frontmatter; keep the
   always-loaded `SKILL.md` short and put detail in `reference/` files read on demand.
2. Put any agents it spawns in `agents/`, named `<skill>-<role>.md`.
3. Scripts go in `skills/<name>/scripts/` with LF line endings (`.gitattributes` enforces
   this) and must not depend on tools beyond `git`, `gh` and `bash`. Optional extras may use
   Python 3 if the skill still works without it (e.g. `/implement`'s token-usage collector).
4. Add a row to the table above and a `README.md` in the skill folder.

## Licence

[Apache 2.0](LICENSE).
