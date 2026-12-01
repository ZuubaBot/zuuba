# Draft: how the cost controller judges a bill

Proposed 2026-11-30 with `hats/zuuba/cost-controller.md`. Not numbered yet. It fills in what `0002-cost-control.md` left to the step that built the hat.

## Decision

1. **The read is a `procedure` job whose brief is in the hat.** There is no playbook for it and no new entry in the profile's routing yet. How one cloud's bill is read is a reader's (`draft-analyst-readers.md`).
2. **A line has moved only when it fits one of five kinds:** new, spike, step, creep, gone. Anything else is the bill's daily wobble and is not reported.
3. **A move is worth a message when, kept up for a month, it would change the whole bill by more than a twentieth.** A new line is always said. The measure is a share of the bill, so it needs no currency and no amount in the hat.
4. **These numbers are defaults written in the hat,** not profile settings: twice the usual day, three days, three weeks, a twentieth.
5. **The bill is read before credits.**
6. **Every cut is a ledger item waiting on the user,** approved only by `cut <n>` for that one cut. A bare "yes" approves none. Cutting has no place on the trust ladder: it never climbs past propose.
7. **An approved cut is an order like any other.** A worker makes the change in the project's own setup files, it is reviewed, and it is released under the release manager's rules.
8. **A declined cut stays declined.** It is closed on the ledger with its reason and is proposed again only if its saving has at least doubled.
9. **Every cut is checked on the bill afterwards.** Seven complete days after its release the line is compared with the week before.
10. **With a limit, the test is the reader's forecast for the month's end against `monthly_limit`,** told once a month and once more if the forecast grows by a tenth.

## Why

- **Named kinds of move, not "anything unusual".** A founder who is messaged about every wobble stops reading. A founder who is messaged only at a limit learns too late. Five kinds that can each be checked against daily figures sit between the two.
- **A share of the bill, not an amount.** No amount is right for two projects, and an amount in a hat would be one project's fact.
- **Before credits,** because a bill paid by credits shows nothing until they run out.
- **No climbing.** `0002-cost-control.md` says changing what runs in the cloud is money and production at once. That does not become safer with practice.
- **In the setup files.** A cut made by hand in the provider's console is put back the next time the project's setup is run. A saving that was configured but never took effect also looks done. Both are why the bill is checked after.
- **Declined stays declined.** The user said no for a reason, usually the risk. Asking again each week wears out the answer.

## Left to later steps

- **The numbers are not proven.** They are judgement written down, not figures taken from a project that ran on them. The first project's reviews should confirm or change each one before the hat is trusted.
- **A playbook for the read,** if the brief grows past what a hat should carry.
- **How often to read.** The profile sets the schedule; whether daily is right is the first project's to show.
- **The bill in the morning report.** One line, proposed for the manager's reporting rules.
