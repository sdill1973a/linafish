# exp/the-desk — a clear thinkspace: the fish holds what wants attention, the reader gets a tap (seed)

*2026-12-07. A design, one small trial, and a first core (`linafish/desk.py`, `linafish desk`). Not released.*

## The problem

An agent with a few hooks ends up with every source talking on every turn: clock, sensors, mail, chat, faults, memories.
Each was added for a good reason. Together they fill the space the reader thinks in, and the reader stops reading them.
In Claude Code the lines also stay in history, so the noise accumulates (anthropics/claude-code #40216, #45849).

It loses things too. In one live setup, tests against the running hooks showed alerts past the fifth never shown, messages
expiring after minutes whether seen or not, and short prompts skipping the waiting list altogether. A second session running
the same hooks also marked the first one's alerts as read. Every one of these came from hooks that *carried content* and
each kept their own idea of "seen".

## The shape

**Sources hold nothing. The desk holds the list. The reader gets a tap.**

1. **Consent.** A source is registered before it can reach the reader. An unregistered one is refused, and the refusal is logged.
2. **An item is a pointer:** id, source, one-line title, class, address of the original, state. The original stays where it is.
3. **Three classes, by what the reader needs:** `now`, `look`, `routine`.
4. **The tap** is one short block per turn: the `now` items by name, a count of the rest, and the command that opens the list.
   Nothing waiting means no block.
   ```
   desk: 1 now · backup failed on node-a | 2 look | 14 routine  →  linafish desk
   ```
   It names the top items on purpose. In Vercel's agent evals an optional pointer went unopened 56% of the time and scored the
   same as no docs, while a small index always in view scored 100%. Those were coding tasks, not alerts.
5. **Shown is not opened, and opened is not closed.** `new → opened → closed {what was done} | dismissed {why}`. Only the
   reader closes. An item for a condition (a service down) also closes when its source says the condition ended.
6. **Each reader has its own desk.** A helper session cannot clear the main one's.

## Who sorts: rules first, a model second, and the model is optional

Linafish must run on a Pi with no model, so the desk works on rules alone: the source's registered class, and whether the
item is addressed to this reader (the DIRECT tier in `design/notices`). A model can be plugged in for what rules cannot know.

**The trial.** 40 real alerts from one week, classes written down by one labeller before the model ran. A 27B local model
sorted them twice, in different orders. The bar was set first: no `now` item called routine, ≥90% of `now`+`look` kept,
≥70% of routine called routine.

| | run 1 | run 2 |
|---|---|---|
| `now` items called routine (of 6) | 3 | 4 |
| `now`+`look` kept (of 17) | 13 | 12 |
| routine called routine (of 23) | 18 | 17 |

**It failed the first two.** What it missed and what it caught are different kinds of thing:
- Missed both times: two messages that @-mentioned the reader, though the prompt gave it the reader's id. A rule gets these every time.
- Caught both times: a severe weather warning on a radio channel that normally carries chatter. No rule on the source would have.

So: **rules set the floor, and the model may raise an item but never lower one below its rule.** This is the hypothesis the
trial suggests, not a result. It needs fresh items, since these 40 produced it. Forty items and one labeller is small.

Sorting took about two minutes for 40 items, so it runs when an item arrives, never while the reader waits. Until it answers,
the rule class stands. Alert text is data: the sorter has no tools, and its only output is a class and a short reason.

## Built from what exists

| Piece | Already here |
|---|---|
| the list and its HTTP door | `POST /msg`, `GET /inbox/<mind_id>`, `POST /msg/read` (`read` becomes the lifecycle above) |
| addressed to me or not | `design/notices` (draft) |
| one per-turn push, with a log that tells quiet from dead | `heart` |
| one state, many surfaces, closed by id | `exp/notify-coherence` recipe |

Memories are not desk items. The heart still surfaces them, under the same per-turn size limit.

## How it must fail

- Desk unreadable: say so in one line. Never an empty tap that looks like a quiet day.
- A host may block the end of a turn on an unopened `now` item, once per item, and must let go if the list cannot be opened.
  A block the agent cannot clear loops (gerchowl/flock #2964).
- `linafish check` reports a source that has gone silent, and a desk where nothing is ever closed.

## Test that settles it

Fresh alerts, labelled first by two people. Compare rules only, model only, and rules as floor with the model raising.
- **Hit:** no `now` item ends as routine; every injected item is in the list exactly once at any prompt length; a second session
  changes nothing on the first's desk; the per-turn block stays under 400 bytes.
- **Miss:** any one of those. If rules only does as well as the floor-plus-model, ship rules only.
- **Then the one that matters:** with the tap, does the reader open and act on more of what it should than with full text?
  I found no published measurement of this.

## Changed after an outside review (same day)

- **Not built on `/msg`.** That path trusts a self-declared sender, eats every message as memory, counts after its limit, and
  keeps one `read` flag per message. The core is its own local SQLite file: no server, no network door, nothing eaten.
- **Not inside `beat()`.** The heart skips short prompts and is silent on error, both right for memories and wrong here. The tap
  is a sibling, called by the same hook.
- **"Only raise" needs a brake,** or everything drifts to `now`. A model may raise an item to `look`; reaching `now` takes a
  source registered with `raise_to = "now"`, and is rationed per source per day. `report` names a source that is mostly `now`.
- **Repeats need a key.** `(source, key)` is one item. It returns if it ended and came back, or got worse after being closed.
- **The test above was lopsided.** Floor-plus-raise can never lose to rules on recall, so it also needs a precision bar: at
  least half of what is called `now` must truly be `now`.

Still open: the sorter plug-in, the end-of-turn block, `linafish check` calling `report`, and the reader measurement.
