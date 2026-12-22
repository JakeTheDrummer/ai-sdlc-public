# /ui-design

A design session you talk to. It draws the screens a ticket needs, changes them with you until
you approve them, and records them where agents can build from them.

| Command | Does |
| --- | --- |
| `/ui-design <topic>` | design a screen or flow, or resume that topic |
| `/ui-design #501 #502` | design what those tickets need |
| `/ui-design #502 --for D-502-1` | settle a lane's parked question by drawing it |

What you get:

- the design on a Claude Design canvas (or Figma, where the repo uses it), for you to review;
- a copy in the repo (`docs/design/screens/`, or wherever the repo keeps designs) with states,
  wording and behaviour written down, in a pull request merged on your yes;
- `Design: <path> (approved <date>)` on each ticket, which is what makes it ready to build;
- a short status file for `/deliver` ([formats](reference/files.md)).

`/deliver` offers one of these sessions, and starts it only on your yes, when a ticket a person
will see has no approved design, goal shaping finds new screens, a lane parks on something that
needs drawing, or you ask the director for UI work. The director never draws, so design work
doesn't run on its long context.

Not for rough ideas that still need requirements and tickets
([`/product-design`](../product-design/README.md)) or for checking a built app against its
design ([`/screenshots`](../screenshots/README.md)).
