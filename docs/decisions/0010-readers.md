# 0010: Readers: how production, usage, tickets and the bill are read

Drafted 2026-11-30, in step 4 of `docs/founding.md`, by the stream that wrote the production playbooks.

## Decision

1. **The error triage playbook names no tool.** It reads whatever `monitoring.errors_from` and `monitoring.usage_from` list, through a **reader** for each: a playbook that knows one tool and nothing else.
2. **A reader is a playbook, not a driver.** It is a folder in the open skill format, named `read-` and the tool's name, with any scripts it needs beside it. The monitoring pack ships the readers for the tools it supports; a project on another tool writes its own and names it on the profile's entry for that source.
3. **The agreement between the two is one page,** `playbooks/log-triage/readers.md`: what a reader is given (the source, the window, the accounts to leave out), the five reads it answers (proof, errors, failures, history, reach), the fields of a row, and eleven rules every reader keeps.
4. **A source with no reader is not read, and the triage says so.** It never reads a tool from memory.
5. **"All clear" has conditions.** Every source was read, every source's proof read came back with something, and the accounts that are not customers were left out or none are declared. Short of that, the read says what it could not see, on its first line.
6. **The baseline is one file with one list,** for every tool. Each entry names its source and carries exactly one test that tells its error from others with the same message. Its format and its rules are one page, `playbooks/log-triage/baseline.md`.
7. **A read never writes the baseline itself.** An entry gets in on the user's `ack`, as `fixed` in the change that fixes the fault, or, by the owner's later decision (`0026-owner-answers.md`), when a scheduled read finds a new signature that is harmless on its face and the manager has it added. An entry leaves only when the code that raised the error is gone or the entry was wrong.
8. **The rule that turns an item into a verdict stays in the on-call hat.** The playbook measures what that rule is fed with, applies it, and proposes. If it cannot read the rule it returns its items `unsorted`, with their facts.
9. **Accounts that are not customers are named in the profile** (`monitoring.test_accounts`: a sentence for a person and a tool that can filter, a command that prints them, or both), not by a playbook and not by a reader.

## Why

- **A playbook, not a driver.** A driver is code the engine calls, with a fixed set of functions. The engine never reads production; a worker does. What a worker needs is a page that says how to ask one tool, and that page can sit beside the scripts that do the asking. It also means a project can add a tool by writing one page, without touching Zuuba.
- **No reader, no read.** On the first project the worst failures of this job were not missed errors. They were reads that returned nothing and were taken for health: a pattern the tool quietly did not support, a region with nothing in it, a field that was never parsed. Each had been written from memory. A reader is where such a lesson is fixed once.
- **A proof read on every source.** An empty answer is the one result a broken read and a healthy product share. Only a read that is known to return something can tell them apart.
- **One list for every tool.** The first project kept one list per tool, with different fields. A second tool would have needed a third list. One entry shape with a named source serves any number of tools.
- **One test per entry.** An entry that matched on a generic message alone once hid a new crash behind an old judgement. The format now has no way to write such an entry without it being reported as a hole.
- **No automatic entries.** The first project let its scheduled read add harmless-looking signatures by itself. Here the on-call hat acknowledges only what is already known, so an automatic entry would be the read promoting its own guess to knowledge. One look by a person is the whole value of "known".
- **The verdict rule in the hat.** What production errors mean is the manager's judgement (`playbooks/README.md`, "Where each rule lives"). Two copies of that table would drift.
- **A command for test accounts.** Which accounts are tests is a fact about one product, and on the first project it could only be read from production's own data. A command keeps that inside the project and lets every reader share one answer.

## The same seam for the bill, usage and support tickets

The cost controller, the data analyst and on call read through readers too. What follows holds for every reader; the page above adds what a reader of production errors must return.

1. **A reader is the same thing everywhere: a playbook for one named tool.** The cost controller reads a cloud's bill through one, the data analyst reads each usage tool through one, and on call reads each support system through one.
2. **A hat says what to ask. A reader knows how to ask that one tool.** No hat names a tool or says how one is read.
3. **A reader is found by the tool's name,** or by the `reader` its profile entry names: `cloud.provider` for the bill; each entry in `monitoring.usage_from` and `monitoring.tickets_from` for the others.
4. **A reader is given three things:**
   - the profile's entry for the source: the tool and its `where` (for the bill, `cloud.provider` and `cloud.region`);
   - the period: a first and a last day in the project's time zone, or for tickets the moment to read from;
   - for usage and tickets, how to tell the accounts to leave out (`monitoring.test_accounts`).
5. **Every reader returns,** beside what was asked for:
   - the period it really covered, and the last day or moment for which the tool's figures are complete;
   - what it could not read, and why;
   - what the read itself cost, when the tool charges for being asked.
6. **A bill reader returns:**
   - the currency;
   - the total so far this month and the forecast for the month's end, each before credits and after, saying whether the forecast is the provider's own or a straight line;
   - every line the provider bills (a service, and within it the kind of use, where the provider gives that), with its charge for each day of the period, its usual day (the middle value of its days in the month before), its total for each complete week, and what its latest level does to a month's bill, as an amount and as a share of the whole;
   - the credits and free allowances left, and the day they end.
7. **A usage reader returns counts, never a share alone:**
   - for an act and a group of accounts, how many did it in the period, by kind of user;
   - for a flow, how many reached each step, in order;
   - for each thing the tool measures, the first and the last day it was seen;
   - what was left out, and how many accounts that was.
8. **A ticket reader returns,** for each ticket opened or changed since the moment given, what `packs/support/spec.md` lists under "What Zuuba needs in order to read tickets".
9. **A reader only reads.** Its access can do nothing else. It saves no report in the tool, marks no ticket as read and changes no setting. Where its secret is kept is the machine's business, never the profile's.
10. **A reader does the sums.** Totals, forecasts and counts come from the tool itself or from a script the reader ships. A hat compares figures; it never works one out.
11. **No reader, no read.** A hat with no reader for a project's tool tells the user once. It does not make one up from memory of how the tool works.


### Why these

- **Advise broadly, automate narrowly.** A hat that described how one cloud's bill is read would be right for one project and wrong for the next. The reader is where one tool's names are allowed to live, as a driver's guide is for an AI tool.
- **"Complete through" is part of every answer** because every bill is late. Read from three large clouds' own documentation on 2026-11-30: two say their cost figures arrive up to a day late, and later for some; one says the current month is an estimate that can change until the invoice closes; the third gives no figure for the delay. A hat that compared yesterday with the day before would report a fall every morning.
- **"What the read cost"** because one of those clouds charges for each request to its cost interface. A cost controller that runs up the bill by reading it is worse than none.
- **Before credits and after,** because a bill covered by credits reads as nothing until the day they end, and that day is the one that hurts.
- **Sums in the reader,** for the reason time and release windows went into the engine (`0008-hats.md`): a model does arithmetic unreliably, and a wrong total sent to a founder costs trust at once.
- **One shape for three kinds of source,** so a contributor who has written one reader knows how to write the next.


### Verified before designing

- Amazon Web Services, "Analyzing your costs and usage with AWS Cost Explorer" (read 2026-11-30): data refreshed at least once every 24 hours, some later; a forecast is offered; each paginated request to the cost interface is charged.
- Microsoft Azure, "Understand Cost Management data" (read 2026-11-30): data within 8 to 24 hours, up to 72 on some accounts; charges are estimates until the invoice, and can change until five days after the period ends; costs shown leave out credits.
- Google Cloud, "Export Cloud Billing data to BigQuery" (read 2026-11-30): exported "automatically throughout the day"; the page gives no figure for how late a charge can arrive.

No reader has been written or run. This is a seam, not a tested interface.


## Left to later steps

- **The monitoring pack and its first readers.** Until it ships, a project supplies its own readers. The first project's present triage steps become its two readers.
- **Whether a reader's scripts must print one fixed format.** The page fixes the fields of a row, not their encoding. The first two readers will show whether that is enough.
- **A check that holds a reader to the page.** Readers are playbooks, so `engine/test_playbooks.py` will hold them to the writing rules once they live under a folder it reads. Nothing yet checks that a reader answers all five reads.
- **Where in a pack a reader sits, and whether it is prose, a script or both.** Settled with the first reader, for the cloud the first project runs on, together with the seam for error sources.
- **Where a reader's access is kept** on a machine.
- **Paid services outside the cloud.** `cloud.provider` names one provider; a project's other bills are not read yet.
- **An engine command for the limit.** Whether the forecast has passed `budget.cloud_bill.monthly_limit` is arithmetic and belongs in the engine once a reader exists to feed it.

## Changed since

- `0026-owner-answers.md`: a scheduled read may have harmless noise added to the baseline without asking.
- `0027-first-readers.md`: the bill reader is named for the provider and the bill (`read-aws-bill`), and is given no period: it always reads the month that holds yesterday and the month before. Every reader's script prints one fixed form.
