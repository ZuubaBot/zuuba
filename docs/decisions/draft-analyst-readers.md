# Draft: what a hat needs from a reader

Proposed 2026-11-30 with the cost controller and data analyst hats and the reading of support tickets. Not numbered yet. The seam for error sources is being designed separately; this one is kept to the same two questions so the two can be made one.

## Decision

1. **A reader is the written steps for reading one named tool,** and it ships in a pack. The cost controller reads a cloud's bill through one, the data analyst reads each usage tool through one, and on call reads each support system through one.
2. **A hat says what to ask. A reader knows how to ask that one tool.** No hat names a tool or says how one is read.
3. **A reader is found by the tool's name:** `cloud.provider` for the bill; the `tool` of each entry in `monitoring.usage_from` and `monitoring.tickets_from` for the others.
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

## Why

- **Advise broadly, automate narrowly.** A hat that described how one cloud's bill is read would be right for one project and wrong for the next. The reader is where one tool's names are allowed to live, as a driver's guide is for an AI tool.
- **"Complete through" is part of every answer** because every bill is late. Read from three large clouds' own documentation on 2026-11-30: two say their cost figures arrive up to a day late, and later for some; one says the current month is an estimate that can change until the invoice closes; the third gives no figure for the delay. A hat that compared yesterday with the day before would report a fall every morning.
- **"What the read cost"** because one of those clouds charges for each request to its cost interface. A cost controller that runs up the bill by reading it is worse than none.
- **Before credits and after,** because a bill covered by credits reads as nothing until the day they end, and that day is the one that hurts.
- **Sums in the reader,** for the reason time and release windows went into the engine (`0008-hats.md`): a model does arithmetic unreliably, and a wrong total sent to a founder costs trust at once.
- **One shape for three kinds of source,** so a contributor who has written one reader knows how to write the next.

## Verified before designing

- Amazon Web Services, "Analyzing your costs and usage with AWS Cost Explorer" (read 2026-11-30): data refreshed at least once every 24 hours, some later; a forecast is offered; each paginated request to the cost interface is charged.
- Microsoft Azure, "Understand Cost Management data" (read 2026-11-30): data within 8 to 24 hours, up to 72 on some accounts; charges are estimates until the invoice, and can change until five days after the period ends; costs shown leave out credits.
- Google Cloud, "Export Cloud Billing data to BigQuery" (read 2026-11-30): exported "automatically throughout the day"; the page gives no figure for how late a charge can arrive.

No reader has been written or run. This is a seam, not a tested interface.

## Left to later steps

- **Where in a pack a reader sits, and whether it is prose, a script or both.** Settled with the first reader, for the cloud the first project runs on, together with the seam for error sources.
- **Where a reader's access is kept** on a machine.
- **Paid services outside the cloud.** `cloud.provider` names one provider; a project's other bills are not read yet.
- **An engine command for the limit.** Whether the forecast has passed `budget.cloud_bill.monthly_limit` is arithmetic and belongs in the engine once a reader exists to feed it.
