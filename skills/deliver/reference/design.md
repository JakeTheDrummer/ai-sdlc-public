# Reference: handing UI work to a design session

The director never draws: a design pass on its long context is the dearest way to do it, and
the owner has to be in the conversation, so a subagent can't do it either. It offers a
`/ui-design` session instead, and reads back one short file.

## When to offer one

| Moment | How the director knows |
| --- | --- |
| **A ticket has no design** | R6 not met (`<implement>/reference/ready.md`, "Design"), at `start` (readiness) or while a tick grooms |
| **Goal shaping** finds new screens or flows | `reference/shaping.md`, step 5 |
| **A lane parks on something to be drawn** | the question's context says `needs drawing:`, or answering it means a new or changed drawing (layout, a state nobody designed, a design behind the app) |
| **The owner asks for UI work** | in chat, in a director session ("Delivery work only", `SKILL.md`) |

**No session needed:**

- A question words can answer ("which label?", "is the app or the design right?") stays in
  the inbox. Offer drawing only if the answer turns out to need it.
- A small change that follows an existing screen: propose `Design: follows <screen>`; the
  owner's yes puts the line on the ticket.
- A `Design:` line with no approval mark: ask whether those designs stand, once, for all of
  them together (`ready.md`).

Group these with the other questions of a launch or tick, one round.

## The offer

One offer per set of screens, not per ticket: batch the tickets of a goal that touch them.

- Say in one line what needs drawing and what it holds.
- Where the app has a session tool, offer to start it, titled `Design · <repo> · <topic>`,
  in its own worktree, with the prompt `/ui-design #501 #502 --goal <id>` (plus
  `--for D-502-1` for parked questions). Otherwise give the owner that prompt for a new
  session.
- **Start it only on the owner's yes.** It takes no lane slot and does not count towards
  the machine's lanes. Lanes and ticks carry on with every ticket it doesn't hold.
- Log it (`python <skill>/scripts/state.py log --repo <repo> "design offered: <topic>, #501
  #502"`), and don't offer the same thing again while the offer is open or its status file
  says `drawing` or `approved`.

A parked question handed to a design session keeps its inbox block, with a line
`Design session: <topic>`, until it is answered.

## Reading it back

Each tick (and `status`), read `<root>/deliver/design/*.md`: status, tickets, pull request,
questions answered, new tickets proposed (layout: the `ui-design` skill's
`reference/files.md`). **Read only these files:** never the pictures, the canvas or the
design diff.

| Status | The director |
| --- | --- |
| `drawing` | holds those tickets; nothing to do |
| `approved` | the pull request is still open: remind the owner once; still held |
| `merged` | checks R6 again for its tickets; ready ones are selected as usual. For each id under *Questions answered* whose answer is in the lane's `run.md`: removes the inbox block, logs it, and the lane resumes |
| `dropped` | the tickets are not ready; say so once |

An id listed as answered but with no answer in `run.md` is still open: the status file is
never itself the owner's answer. A proposed new ticket is raised only on the owner's yes,
and joins a goal only when they say.
