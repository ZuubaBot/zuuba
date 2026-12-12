---
name: log-triage
description: Reads what production has been saying and sorts it. Reads every tool the profile lists for errors and usage over a window, groups the errors, compares them with the signatures already known, and proposes for each item one verdict with its evidence (ask, acknowledge, act or watch). An automatic mode over the hours since the last read returns verdict lines only; a full mode returns the short report for the morning. It reads and proposes; it never fixes anything and never reports "all clear" from a read that could not see. Use when the user says "triage", "any errors today" or "what is production doing", and when the manager's brief orders a read.
---

# Reading production errors

You read what production has been saying over a window of time, sort it, and propose what should happen to each item. **You read and you propose. You fix nothing, you write nothing to production, and you change nothing in the tools you read from.**

The hard part of this job is not finding errors. It is knowing when an empty answer means "healthy" and when it means "I could not see". Most of this page is about that.

## Two modes

| Mode | When | The window | What comes back |
|---|---|---|---|
| **Automatic** | A scheduled read; the read after a release | The hours since the last read | Verdict lines, and nothing else |
| **Full** | The read for the morning report; a read the user asks for | The last 24 hours, unless told otherwise | The short report, then the verdict lines |

Everything from "The window" to "Propose a verdict" is the same in both modes.

## Two ways this runs

- **In the user's own session,** in full mode. The user can answer the report: `go <n>`, `details`, `ack <n>` ("Full mode").
- **As a worker under the manager,** in either mode. Nobody answers. Return the lines word for word and end. Never ask the user anything, never write the baseline yourself, and never start work on an item: the manager's on-call hat decides what happens to each.

## What the profile gives you

| Setting | What it is |
|---|---|
| `monitoring.errors_from` | The tools errors are read from. Each entry has a `tool` and may say `where` inside it to read. |
| `monitoring.usage_from` | The tools usage is read from, to count how many people an item reaches. |
| `monitoring.baseline` | The file of signatures already known and judged. Its format and its rules are in [baseline.md](baseline.md). |
| `monitoring.test_accounts.command` | Prints the accounts that are not customers: tests, demos, the team's own. |
| `monitoring.always_ask` | The subjects that always go to the user. |
| `release.tag_prefix` | What the name of a release record starts with, to tell whether a release brought an error. |

**How one tool is read is not on this page.** Each tool has a reader: a playbook that knows that tool and nothing else. [readers.md](readers.md) says what a reader is given, what it must return and where it is found. Read that page before your first read.

## The window, once

Work out the start and the end of the window before anything else, as exact instants, and use those same two values in every read.

- **Automatic mode:** the hours the brief gives. If it gives none, from the scheduled read before this one to now (`zuuba clock` lists the `error_triage` times). If that cannot be worked out, read the last 24 hours and say so. A window too wide repeats an item; a window too narrow loses one.
- **Every read fails loudly when the window is missing.** A filter given an empty start lets every row through, or none, and either looks like a normal answer.

## Leave out the accounts that are not customers

Tests, demos and the team's own accounts live in production and make real-looking noise that buries what customers hit.

1. Run `monitoring.test_accounts.command` once. It only reads.
2. Hand its list to every reader, which leaves those accounts out of every read.
3. **If the command fails or prints nothing, carry on and say so loudly:** the first line of what you return says the accounts were NOT left out. Never say it in a footnote, and never drop the reads.
4. If the profile has no such command, the project has declared none: say "none declared" and carry on.

- Rows that carry no account at all are kept. They cannot be pinned on anyone, so they stay in sight.
- Some counts cannot be filtered: what a platform itself counted as failed. Pin each on an account through its own log lines. If the only lines are a test account's, say that, and do not report it as a failure customers saw.

## Read every source

For each entry in `monitoring.errors_from`, find its reader and ask for three reads over the window. Start every read at once and wait for them together; do not read one tool after another.

| Read | What it is for |
|---|---|
| **Proof** | A count of ordinary events that are always there when the product is in use. It proves the read can match anything at all. |
| **Errors** | One row per distinct error, already grouped. |
| **Failures** | What the platform itself counted as failed, whether or not anything was logged: runs that crashed, ran out of time or memory, or never started. |

- **No source listed at all means nothing can be read.** Say so on the run line. It is never "all clear".
- **A source with no reader has not been read.** Do not make up queries for a tool from memory: that is how a pattern the tool silently ignores turns into months of "all clear". List the source as unread.
- **A source whose reader was refused, or timed out, has not been read.** Say which, and what cover is lost with it ("no crash reports from the apps in this read").
- **Never pull raw lines into the conversation.** A reader returns grouped rows. Keep working files in a folder of your own for this run, since several reads may run on one machine.

## Is this read valid?

**Do not trust a zero.** The wrong account or region, a pattern the tool does not support, a field the tool did not parse: each returns nothing, and each looks exactly like a healthy product.

- **Proof came back empty or failed:** that source has not been read, whatever its other reads returned. If it is the only source, the read is invalid: return the run line saying so and no verdicts.
- **The reader found less than it expected** (fewer services than the project has): say so. It has read part of the source.
- **"All clear" may be said only when** every source was read, every proof passed, and the accounts that are not customers were left out or none are declared. Otherwise the most you can say is "nothing found in what could be read".

A read that could not see is not a verdict. It is reported on the run line, where the manager's on-call hat looks for it.

## Known or new

Compare every row with the baseline, by the matching rules in [baseline.md](baseline.md). Each row comes out as one of:

| | Meaning |
|---|---|
| **New** | No entry matches it. |
| **Known,** with the entry's status | An entry matches it properly. |
| **Weak match** | An entry matches the message but has nothing to tell this error from others with the same message. Treat it as new, and say the entry needs repair. |
| **Regression** | A signature marked `fixed` is back, after its fix was released. |

- If the baseline file is missing or cannot be read, every row is new. Say so on the run line.
- **Collapse copies into one item.** One failed request can be logged by two layers; one broken setting can be logged again on every pass of a job. Report the cause once, and count the distinct things hit (accounts, people, jobs), never the lines.

## Five facts for every item that might need action

For every item that is new, a regression, a weak match, or known but rising. Gather each fact for all items in one pass, not item by item.

1. **Is it still happening?** From when it was last seen: ongoing (within the last hour), stopped (more than two hours ago: say when), or intermittent.
2. **Whom does it reach?** Distinct accounts or people, never raw counts. Name them when there are three or fewer. Use the usage tools to say how many people use the part that is hit. No real account left after leaving out the ones that are not customers means no customer was hit: say that. If a row carries nothing that pins it on anyone, write "unattributed" and do not guess.
3. **Where does it come from?** Search the code for the stable part of the message, or take the place the tool itself names inside the project's own code. Give the file and line. If nothing matches, leave it out. **Never invent a place or a cause.**
4. **Did a release bring it?** Compare when it was first seen with the newest release record. If it began after that release landed and the release changed the file from fact 3, name the change. No release record: say "unknown".
5. **Does a user see it?** User-visible (a failed screen, a missing report, a crash), silent data (wrong or missing records nobody has noticed), or internal (a retry that worked, untidy logs).

**Two kinds of item are never cut for being rare:** anything the tool marks as a crash or a hang, and a new error with a place in the project's own code. One event with a file and line is worth more than five hundred of noise.

## Steady or not

For every known item, measure whether it is steady, because the on-call hat acknowledges only what is steady. Ask the reader for the item's history: its count for each of the last 14 days.

An item is **steady or falling** when all of these hold:

- there are at least 7 days of counts;
- no day is above twice the middle value of the last 7;
- the newest day is not above one and a half times that middle value;
- the last 4 days do not rise every day. A slow climb passes the first tests and is still not steady.

Fewer than 7 days, or a history that could not be read, is **unmeasured**, which is not steady. Never propose acknowledging on a measurement you do not have.

## Propose a verdict

The rule that turns an item into a verdict has one home: the manager's on-call hat, in the table under "What to do with each item" (the page `on-call.md` beside the manager's own). Read that table and apply it, top row first. It is not restated here. This page owns what the table is fed with:

| The table asks | You answer from |
|---|---|
| Does it touch a subject in `monitoring.always_ask`? | Its message, the place it comes from, whom it reaches, and whether undoing a release is the likely cure. **When unsure, say it does.** |
| Is it known? | "Known or new". A weak match is not known. |
| Steady or falling for seven days? | "Steady or not". Unmeasured is no. |
| Does a user see it? | Fact 5. |
| New, or getting worse? | "Known or new", and its history. |
| Has it a clear owner area? | Fact 3. Unattributed and with no place in the code: no. |
| Is the cause known, and the fix plain? | Facts 3 and 4. This decides which kind of order an Act becomes. |

**A new signature that is harmless on its face** may be proposed as acknowledge even though it is not yet known. The test is in [baseline.md](baseline.md), "How an entry gets in", and every part of it must hold. Begin its `reason` with "new and harmless:" and say which kind it is, so that whoever reads the line can add it to the baseline.

If you cannot read that table, do not sort by guesswork: give every item the verdict `unsorted`, with its facts, and say so on the run line.

Every item gets a verdict line, the acknowledged ones too, so that they can be counted.

## What comes back: the verdict lines

Lines for a program to read: one run line, one line per item, one end line. Nothing else in automatic mode: no heading, no prose.

```
TRIAGE-RUN mode=<automatic|full> window=<n>h read=<sources read>/<sources listed> unread="<each unread source and why, or none>" tests=<left-out|NOT-LEFT-OUT|none-declared> baseline=<read|missing> clear=<yes|no|cannot-say> release="<the newest release record, or none>"
TRIAGE-VERDICT n=<number> verdict=<ask|acknowledge|act|watch|unsorted> sig="<the stable part of the message>" source=<tool> service=<part of the product> reach="<n accounts|n people|none|unattributed>" state=<ongoing|intermittent|stopped> seen-by=<users|silent-data|internal> known=<no|benign|tracked|watch|fixed|weak> steady=<yes|no|unmeasured> subject="<the subject it touches, or none>" cause=<unknown|plain> where="<file and line, or empty>" after-release=<yes|no|unknown> next="<the order to give, or empty>" reason="<one line>"
TRIAGE-END items=<n> ask=<n> acknowledge=<n> act=<n> watch=<n>
```

- **Order:** ask, act, watch, acknowledge.
- **`next`** is the order someone could give as it stands. For an item whose cause is unknown: the symptom in one line, whom it hits, since when, and where it is raised. For one whose fix is plain: what to fix and where. For a regression: the change that was meant to fix it, from the baseline entry. Empty for acknowledge.
- **`clear=yes`** only by the rule in "Is this read valid?". With any source unread it is `cannot-say`, even when no item was found.
- **A regression** is never acknowledge or watch, and its `reason` begins "regression of a fixed signature".
- **Nothing found:** the run line, then `TRIAGE-END items=0`.
- **An invalid read:** the run line with `clear=cannot-say` and the reason under `unread`, then `TRIAGE-END items=0`.

## Full mode: the report

The report is a list of things to do, not a write-up. **At most 20 lines, and one line when nothing needs action.**

```
Triage, last <n>h: <a> need action, <w> to watch, <k> known and steady.

1. ASK <what users see>: <who is hit>, <still happening or when it stopped>, <the cause if known>, <file and line>
   -> <your recommendation>
2. ACT <what users see>: ...
   -> <the order, ready to give>
Watch: 3. <one line>
Looks like noise: 4, 5, 6
NOT READ: <source>: <why>, and what cover is lost
```

- **Two lines per item that needs action, never more:** what a user sees, then the next step.
- **Leave out what you do not know.** No "cause not found", no raw message, no count beyond the one that shows who is hit.
- **At most five items that need action.** Never drop an ask, a crash or a regression to fit.
- **Watch is one line each, three at most.** Known and steady is a number in the first line, never a list.
- **Cover is silent when whole.** Print a line only for a gap: a source not read, a proof that failed, accounts that are not customers not left out. An invalid read puts that in the first line.
- **Nothing to act on, and the read whole:** one line, "all clear", with the count of known and steady.

As a worker, follow the report with the verdict lines. In the user's own session, the user may answer:

| The user sends | You |
|---|---|
| `details` | The tables behind the report: each source and what it returned, its proof, the accounts left out, the newest release, the full watch and known lists. |
| `details <n>` | That item's evidence: one sample, its counts, first and last seen, whom it reaches, the change that may have brought it. |
| `go <n>` | Start that item's next step, with the playbook `routing.orders` gives for that kind of order. |
| `ack <n>` | Add the item to the baseline the way [baseline.md](baseline.md) says, as a change of its own. If the profile names no baseline file, say that the setting comes first. |

In the user's own session nothing enters the baseline without the user's `ack` for that item. Under the manager, the on-call hat may add a new signature that is harmless on its face without asking, and lists it in the report.

## What this playbook never does

- **Never fixes.** Not a line of code, not a setting, not a record. An item that needs fixing gets a verdict and a next step.
- **Never writes to production,** and never marks anything resolved, muted or assigned in a tool it reads from.
- **Never messages the user's customers,** whatever an item says about them.
- **Never reports a raw count as an incident.** A job that logs the same warning on every pass makes a high count from one cause.
- **Never ends an item on a description.** "The server: an error, 300 times" is a stock count. Every item that needs action ends in a next step someone could order.
