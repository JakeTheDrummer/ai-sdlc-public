# Dispatching a lane

A lane is its own top-level session, never a subagent: `/implement` starts its planner and
implementer as subagents, and a subagent cannot start subagents. Lanes run as **local
desktop sessions** the owner can open and watch.

## Before dispatching

- The ticket is `ready` in `graph.sh` and passes `ready.md`.
- A slot is free (`slot.sh list`) that this ticket's goal may use, and the running lanes of
  every goal are below this machine's `lanes` (`<harness>/reference/machine.md`): `state.py plan` (`reference/state.md`)
  says which. A goal pinned to slots (`slots:` in the goals) runs only there; an unpinned
  goal never takes a slot another goal pins.
- The ticket has no lane of another goal that is not `done`.
- No running lane's brief lists the same files (read their `brief.md` "Changes" paths).
- Today's spend is under this machine's `spend.per_day_usd`, and dispatching isn't stopped.

## How

1. Seed the run: `REPO=<repo> bash <implement>/scripts/run.sh issue <n> --load`; set `Goal: <label>`
   and `Goal uid: <uid>` in its `run.md` State (`goals.py resolve --repo <repo> <label>`; the
   label alone, never its outcome after it). Emit `ROLE=director run.sh emit <n> - director dispatch slot=<k>`.
   With `ticket_page: on` (`implement.config.json`), publish the ticket's first page now
   (`<implement>/reference/ticket-page.md`, "Publishing it"): the lane has no artifacts tools,
   so the director publishes it here and at each tick.
2. **Choose the model** (below, "The lane's model") and record it.
3. **Prepare the worktree.** With `lane_tools.slim` (the default), the lane's folder must
   exist before its session starts, so the director makes it (or uses the slot's fixed one)
   and writes the lane's settings into it (below, "A slimmer lane session"). Without it, the
   app may make the worktree as before.
4. Start the session, **in that worktree**, on the chosen model, with the prompt
   ```
   /implement <n> --lane --slot <k> --goal <goal id>
   ```
   - **Fixed worktree** (`slot.sh worktree <k>` prints one; the repo never creates or deletes
     worktrees): the lane runs there. Check it is clean (`git -C <wt> status --porcelain`
     empty) and holds no unmerged work (its branch merged, or detached); otherwise don't
     dispatch to it and tell the owner. Then `git -C <wt> fetch origin` and
     `git -C <wt> switch --detach origin/<default>`; the lane cuts its own branch there
     (`build.md` step 2, "Already in a worktree"). Start the session **in that folder**
     without a new worktree (desktop: the session tool with that folder and no worktree of
     its own; terminal: `claude "…"` from that folder).
   - **Claude desktop app:** its session tool, with the prompt above, the title
     `Lane <k> · #<n> <short title>` and `model` set to the chosen one. With a slim session,
     start it **in the worktree you prepared, with no worktree of its own**
     (`git worktree add --no-track -b <type>/<branch_key>-<n> <repo>/.claude/worktrees/<branch_key>-<n> origin/<default>`
     first, when it is not a slot's fixed worktree); otherwise in this project with its own
     worktree. The app takes a `model` of the director's family or cheaper; when it starts the
     lane on another model than the one chosen (the director runs on Sonnet and chose Opus),
     switch it (`set_session_model`, which the app may ask the owner to allow) or tell the
     owner, and record what it runs on. Keep the session's name and id for step 5.
   - **No session tool:** a terminal tab, from the worktree you created:
     `claude --model <sonnet|opus> "/implement <n> --lane --slot <k> --goal <id>"` in that
     folder. Use the app's terminal tool if there is one; otherwise give the owner the
     commands.
5. Record the lane, in one call:
   ```sh
   python <skill>/scripts/state.py lane --repo <repo> --issue <n> --goal <goal id> --lane <k> --status running \
     --session <session id> --name <session name> --model <sonnet|opus> --reason "<reason>" \
     --log "dispatch #<n> (<goal id>) slot <k>"
   ```
   A resumed lane is the same call (its row is updated and keeps its goal; the time comes
   from the clock).

## The lane's model

The lane's coordinator (the `/implement --lane` session) runs on Sonnet or Opus. It drives
the gates and re-reads its context on every call, so it is most of a lane's cost; the
thinking that needs Opus is the planner's, which runs on Opus from its own agent definition
whatever the coordinator runs on (never pass the planner a `model`).

With `lane_model: auto` (the default) the director picks, per dispatch, the first that holds:

| Opus when | Read from |
| --- | --- |
| Size L or XL | the board's Size, else the issue |
| Complex tier (once planned) | `run.md` State `Tier:` |
| high-risk paths: the brief's or issue's files match `high_risk_paths`, or touch a migration, an API or event contract, auth, permissions, payments, secrets or CI (the low-risk checklist's line 3) | `brief.md` "Changes", the issue |
| sent back with changes: resuming after a `merge_approval` answered `changes:` | `run.md` *Product decisions* |
| checks failed twice: two full check runs with `first_pass=false`, or the lane reported `FAILED` twice | the slice's `checks` events; `run.md` Log |

Otherwise **Sonnet**: XS–M tickets at the Inline or Standard tier (or not yet planned).

**Overrides.** `lane_model` `sonnet` or `opus` in the machine's settings fixes it for this machine.
For one dispatch, the owner names it in chat ("run #502 on Opus", in a launch or pivot
approval or any message): record it as the lane's model with the reason `owner`
(`state.py lane … --model <m> --reason owner`),
and it holds for that lane until it ends. Precedence: the owner's word for the lane, then
`lane_model`, then the rules above.

**Record it** at every dispatch, a resume included (the choice can change, e.g. after
`changes:`):
`REPO=<repo> ROLE=director bash <implement>/scripts/run.sh decision <n> <slice> M-<n>-<k> model_choice agent taken "<model>: <reason>"`
(`k` counts this issue's dispatches; an owner override is recorded as `owner answered`
instead), and pass `--model` and `--reason` when the lane is recorded (step 5). The
reason is short: `M, standard tier`, `L`, `high-risk path db/migrations`, `changes requested`,
`checks failed twice`, `lane_model: opus`, `owner`.

## A slimmer lane session

About 57K tokens of every session's base context is Claude Code's prompt, tools, connector
instructions and skills, most of which a lane never uses, and a lane re-reads it on every
call. With `lane_tools.slim` (the default), the director writes the lane's own
`<worktree>/.claude/settings.local.json` before starting it:

```sh
python <skill>/scripts/lane_settings.py <worktree> --repo <repo path> \
  [--keep-plugin <id>]... [--keep-skill <name>]... [--connectors auto|on|off] [--deny-mcp <server>]...
```

(from `autonomy.yaml`'s `lane_tools`; the defaults need no flags). Claude Code reads that
file for sessions in that folder only, so the director's own session is unaffected. It
turns off every plugin and personal skill except ai-sdlc's (not `ui-design`: a lane never
draws) and the ones kept, the claude.ai
connectors, and the tools of the app servers in `deny_mcp`. It keeps what a lane uses:
git, gh and the shell (built-in tools), the ai-sdlc skills and agents, Claude Code's own
skills, the app's session tools, the browser tools (a hand check), the repo's own `.mcp.json`
servers, the figma plugin and the claude.ai connectors when the screenshots compare with
Figma designs, and the artifacts tools when the designs are a Claude Design canvas. It only
adds to the file: a setting already there wins. It needs Python 3.9+; without it, say so once
and dispatch unslimmed.

A setting that turns off something the lane then needs shows up as a lane that cannot do a
step (a design it cannot open): add it to `keep_plugins` / `keep_skills` / `claude_ai_connectors`
with the owner and re-dispatch.

What this rests on (Claude Code 2.1.305, measured): a folder's `settings.local.json` takes
`enabledPlugins` (`false` per plugin, claude.ai plugins as `<name>@synced`), `skillOverrides`
(`"off"` per skill), `disableClaudeAiConnectors`, and `permissions.deny` (`mcp__<server>`
removes that server's tools from the context). Together they took a session from 176 tools
and 90 skills to 29 and 39. The desktop app's own connector switch is account-wide, so it is
never used for a lane.

A parked lane resumes the same way, with the same prompt, in **its existing worktree**
(`run.md` names it) and whichever slot is free, its model chosen again and its settings
already in place. So does a lane whose `merge_approval` was
answered `changes: <note>`: it reads the answer from `run.md` and works on the same branch
and PR. A lane the director parked (`pivot-…`,
`stop-…`) is unparked first: `ROLE=director run.sh unpark <n> <slice>`.

## Ending a lane

When its `run.md` shows `Stage: merged` (auto-merged) or its PR is merged by the owner
(`gh pr view <pr> --json state`): emit `director lane_end`, release its slot if it still
holds one, remove its worktree only if the lane's session has ended and nothing is
uncommitted (`git -C <wt> status --porcelain` empty) **and it is not a slot's fixed
worktree** (those are detached on `origin/<default>` instead and kept), remove its open
`merge_approval` block from `inbox.md`, and mark it done:
`python <skill>/scripts/state.py lane --repo <repo> --issue <n> --status done --pr <pr> --log "<what ended it>"`.
When the owner merged the PR and the run's `run.json` `outcome` is not `done`, first run
`ROLE=director run.sh merged <n> <slice> <pr> owner` (it sets the stage and the outcome, and
collects usage).

After the merge, withdraw the slice's open question records, so none shows as open for a PR that
is gone, then rewrite `run.md`'s section:

```sh
for f in $(python <implement>/scripts/questions.py open --run-dir <root>/<n> --slice <slice>); do
  python <implement>/scripts/questions.py withdraw "$f" --reason "PR #<pr> merged"
done
python <implement>/scripts/questions.py sync-run <root>/<n>
```
