---
name: read-aws-bill
description: Reads the cloud bill from Amazon Web Services, for the cost controller. Returns, for this month so far and the whole month before, the currency, the total and the forecast for the month's end before credits and after (saying whose forecast it is), every billed line with its charge for each day, its usual day, its weekly totals and what its latest level does to a month's bill as an amount and a share, the credits and free allowances left and the day they end, the last day whose charges are complete, what it could not read and what the read itself cost. It does every sum and only reads. Use when the profile's cloud.provider is aws.
---

# Reading the bill from Amazon Web Services

You read what one account at Amazon Web Services has been charged. **You only read.** You change nothing that runs, buy nothing, set no budget and save no report.

What a bill reader must return is in the decision record on readers, under "A bill reader returns". The form of what comes back is in the pack's `README.md`, "What every reader prints". This page adds what is true of this one provider.

All of it is done by the script `aws_bill.py` beside this page. **Every figure comes from the script.** Never add up, average or project a bill yourself.

## What you are given

| From | Argument | What it is |
|---|---|---|
| Nothing | `--region` | Leave it out. The provider's cost interface has one address, in one region, for every account, and the script asks there. It is not the region the product runs in (`cloud.region`). |
| The machine | `--access` | The machine's access file, if it has one (the pack's `README.md`, "Where access is kept"). |

There is no period to give. The script reads the month that holds yesterday and the whole month before it, which is what the cost controller asks for. On the first day of a month, that is the month just ended and the one before.

## The read

```
python3 aws_bill.py bill
```

It asks the provider's cost interface three or four times, and each request is charged: `cost` says how many and what that came to. **Run it once for a review, and work from its answer.** Do not run it again to look at one line.

## What comes back

| Field | What it holds |
|---|---|
| `currency` | The currency of every amount. Nothing is converted. |
| `covered`, `complete-through` | The first and last day read, and the last day whose charges have settled. Compare nothing newer than that day. |
| `total` | For `this-month` and `last-month`: the bill `before-credits`, the `credits` applied (a negative amount) and the bill `after-credits`. |
| `forecast` | For the month's end, `before-credits` and `after-credits`: the `amount`, and `by`, which says whose it is. |
| `whole-bill` | What every share below is a share of: last month's bill before credits, or this month's forecast when there was no last month. |
| `days`, `weeks` | The days read, in order, and each whole week (Monday to Sunday) that ended by the last complete day, with the bill's total for it. |
| `rows` | One for each line the provider bills: a service and, within it, a kind of use. |
| `credits` | What is `left`, in which currency, and `ends-first`: the soonest day any of it ends. Under `each`, every credit with its own amount and end day. Under `plan`, the account's free plan, if it is on one. |
| `allowances` | Each free allowance: how much is used, the provider's own guess for the month's end, the limit, and the share used. |

`by` on a forecast is one of:

| `by` | Meaning |
|---|---|
| `provider` | The days so far, as charged, plus the provider's own forecast for the days left. |
| `straight-line` | The average of this month's complete days, kept up for the whole month. `why` says over how many days. |
| `actual` | The month is over: this is what it came to. |
| `none` | No complete day yet this month, and no forecast from the provider. There is nothing honest to say. |

In a line's row:

| Field | What it holds |
|---|---|
| `line`, `service`, `use` | The provider's names. Say what the line does for this product, not only these. |
| `days` | Its charge for each day, in the order of the answer's `days`. |
| `this-month`, `last-month` | Its totals, before credits. |
| `new` | True when it was not charged on any day of last month. |
| `usual-day` | The middle value of its days last month. Empty for a new line. |
| `last-complete-day` | Its charge on the last complete day. For a spike. |
| `level` | The middle value of its last three complete days. For a step. |
| `a-month-at-level`, `a-month-at-last-day` | That rate kept up for a whole month: the `amount`, the `change` against a month of usual days, and that change's `share` of the whole bill. |
| `weeks` | Its total for each week, in the order of the answer's `weeks`. For a creep. |
| `days-charged`, `last-charged` | On how many days it was charged last month and this month, and the last day it was. For a line that has gone. |

**Exit 0** means the answer is in the JSON, and `unread` lists any part that did not come back. **Exit 1** means the bill was not read: `fault` says why.

## Rules this reader keeps

1. **Before credits and after, kept apart.** The lines are asked for with credits and refunds taken out. Credits hide a bill until the day they end; that day is under `credits`.
2. **The newest days are not complete.** The provider says its figures are refreshed at least once a day, and some later. The script treats today and yesterday as unsettled, and names the last complete day.
3. **Days are days of universal time.** That is how the provider cuts them, whatever the project's time zone.
4. **A forecast says whose it is.** The provider gives none for an account with too little history, and none to a sign-in without that right. A straight line then stands in, says so, and the missing forecast is listed under `unread`.
5. **The forecast after credits is always a straight line.** The provider's documentation does not say what its own forecast does with credits. A straight line does not know that credits can run out before the month ends: read it beside the credits left.
6. **Every page is followed, and every page is paid for.** The cost interface answers in pages and charges for each one.
7. **Nothing is added across currencies.** A bill in two currencies stops the read.
8. **The lines must add up to the day.** If they do not, the answer says by how much under `missing`.
9. **Credits that cannot be read are said, and the bill still comes back.** An older client does not know the question about credits at all.

## What this reader cannot tell you

- **Whether a charge is waste or growth.** That needs usage beside it, and is the cost controller's to judge.
- **This month for certain.** Every figure for an open month is an estimate until the provider closes it. Tax and some fees land once, after the month ends.
- **When a free allowance ends.** The provider gives the limit and the use, not a day.
- **Anything the project pays another company.**
- **Costs spread over time.** The measure is what was charged on each day. A plan paid for a year ahead shows on the day it was bought.

## When it is refused

| `fault` | What it means | What to say |
|---|---|---|
| `signed-out` | The sign-in on this machine has run out. | The user signs the client in again on that machine. |
| `not-allowed` | The sign-in works but may not read costs, or the account has never opened its cost pages. | Which right is missing. The provider's cost pages must be opened once in its console by the account's owner, and take about a day to fill. |
| `no-access`, `tool-missing` | The client has no usable sign-in, or is not installed. | That, and on which machine. |
| `no-region` | The client was given no region and has none of its own. | Pass `cloud.region`. |

With any of these the bill has not been read. Never report "nothing moved" from a read that could not see.

## Access

The script runs Amazon's command-line client and never opens the client's files. The sign-in needs four rights, all of them reads: costs and usage, the cost forecast, the account's credits, and the free allowances with the free plan. The provider's ready-made policy for reading bills covers three of them and leaves out the forecast; without it the forecast is a straight line. Give the sign-in nothing else: it should not be able to see or change what runs.

## What is not settled

- **The region.** The provider's documentation gives its cost interface one address, in one region, for every account. The script asks that region. Whether the questions about credits and free allowances are answered from the same region is not in the documentation: the first real read will show.
- **The sign of a credit.** The documentation says a refund is a negative amount and does not say it of a credit. The script takes no view: the bill after credits is every kind of charge added up as the provider gave it.

## Checked against the provider's documentation

Read on 2026-11-30, in the AWS CLI reference (version 2.43.0), the Cost Explorer API reference and user guide, the Billing user guide, the managed policy reference and the Cost Explorer pricing page.

**Confirmed there:** the two commands for costs and their options; that the end day of a period is not included; two groupings at most; the kinds of charge, and the filter that leaves two of them out; that an amount is a text and comes with its unit; that pages are followed by hand; that a forecast must start today, may be filtered by kind of charge, and is refused without enough history; that figures are refreshed at least once every 24 hours and some later, that the open month is an estimate, and that days are days of universal time; the charge for each request and each further page; the one address of the cost interface; that the cost pages must be opened in the console first; the rights each command needs, and what the ready-made policy lacks; the command that lists credits with what is left and the day each ends, and the two about the free plan and free allowances.

**Not in the documentation:** what the provider's forecast does with credits; whether the client reaches the cost interface from another region; what the questions about credits and allowances cost, if anything; how long after a month ends its bill is final.

Nothing here has been run against a real account.
