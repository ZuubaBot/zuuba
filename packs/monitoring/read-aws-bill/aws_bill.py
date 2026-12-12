#!/usr/bin/env python3
"""aws_bill.py: read the bill from Amazon Web Services. It only reads.

  aws_bill.py bill [--region R] [--settle-days N] [--access FILE]

It reads the month that holds yesterday and the whole month before it, which is
what the cost controller asks for, and does every sum: totals and the forecast
for the month's end, each before credits and after; every billed line by day,
with its usual day, its weeks and what its latest level does to a month's
bill; the credits and free allowances left. It runs Amazon's own command-line
client, which holds the sign-in. One JSON document comes back, in the pack's
form (README.md, "What every reader prints"). SKILL.md beside this file says
what each figure means.
"""

import datetime as dt
import json
import os
import statistics
import sys
from decimal import Decimal

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import readerkit as kit  # noqa: E402

READER = "read-aws-bill"
METRIC = "UnblendedCost"
CREDITS = ("Credit", "Refund")     # the kinds of charge that pay a bill down
NOT_CREDITS = json.dumps({"Not": {"Dimensions": {"Key": "RECORD_TYPE", "Values": list(CREDITS)}}})
REQUEST_PRICE = Decimal("0.01")    # what the provider charges for each request to its cost interface, in USD
PAGES = 50
CANNOT_TELL = [
    "Days here are days of universal time, whatever the project's time zone.",
    "This month's figures are estimates until the provider closes the month, and the newest days read low.",
    "Only this provider's bill is read. What the project pays other services is not here.",
    "The forecast after credits is a straight line. It does not know that credits can run out before the month ends: read it beside the credits left.",
    "The provider forecasts only the days still to come. The days so far are added as they stand.",
]


# The provider's cost interface has one address, in this one region, for every
# account, wherever the account's own things run. That is the provider's fact,
# not a project's, so it is written here and not taken from the profile.
COST_REGION = "us-east-1"

def parse():
    p = kit.Parser(prog="aws_bill.py")
    p.add_argument("read", choices=["bill"])
    p.add_argument("--region", default="")   # only to override COST_REGION
    p.add_argument("--settle-days", type=int, default=2, help="today and the days before it that are not complete yet")
    p.add_argument("--access", default="", metavar="FILE")
    a = p.parse_args()
    if a.settle_days < 1:
        raise kit.Stop("bad-arguments", "--settle-days must be 1 or more: today is never complete", status=2)
    return a


def money(x):
    return None if x is None else float(round(Decimal(x), 4))


def span(first, last):
    return [first + dt.timedelta(days=n) for n in range((last - first).days + 1)]


def middle(values):
    return Decimal(statistics.median(values)) if values else None


def cost_pages(aws, first, after, *more):
    """Every page of one question to the cost interface. Each page is charged."""
    rows, token, units = [], None, set()
    for _ in range(PAGES):
        got = aws.must("ce", "get-cost-and-usage", "--time-period", "Start=%s,End=%s" % (first, after), "--granularity", "DAILY",
                       "--metrics", METRIC, *more, *(["--next-page-token", token] if token else []))
        for day in got.get("ResultsByTime") or []:
            when = dt.date.fromisoformat(day["TimePeriod"]["Start"])
            for group in day.get("Groups") or []:
                cell = group["Metrics"][METRIC]
                units.add(cell.get("Unit"))
                rows.append((when, tuple(group["Keys"]), Decimal(cell["Amount"])))
        token = got.get("NextPageToken")
        if not token:
            return rows, units, False
    return rows, units, True


def share(change, whole):
    return None if not whole or change is None else float(round(change / whole, 4))


def read_bill(a, aws):
    today = kit.now().date()
    last = today - dt.timedelta(days=1)                      # the newest day that can have any figure at all
    complete = today - dt.timedelta(days=a.settle_days)      # the newest day whose figures have settled
    this_first = last.replace(day=1)
    next_first = (this_first + dt.timedelta(days=32)).replace(day=1)
    prev_first = (this_first - dt.timedelta(days=1)).replace(day=1)
    days, in_month = span(prev_first, last), (next_first - this_first).days
    this, prev = [d for d in days if d >= this_first], [d for d in days if d < this_first]
    settled = [d for d in days if d <= complete]
    who = aws.account()
    unread, missing = [], []

    # 1. Every billed line by day, before credits. 2. Every kind of charge by day, credits among them.
    lines_raw, units, cut = cost_pages(aws, prev_first, today, "--group-by", "Type=DIMENSION,Key=SERVICE",
                                       "Type=DIMENSION,Key=USAGE_TYPE", "--filter", NOT_CREDITS)
    kinds_raw, units2, cut2 = cost_pages(aws, prev_first, today, "--group-by", "Type=DIMENSION,Key=RECORD_TYPE")
    if cut or cut2:
        unread.append({"what": "every line of the bill", "why": "more than %d pages; the totals here are short" % PAGES})
    units = {u for u in units | units2 if u and u != "N/A"}
    if len(units) > 1:
        raise kit.Stop("failed", "the bill came back in more than one currency: %s" % ", ".join(sorted(units)),
                       "Nothing is added across currencies. Read the bill in the provider's console.")
    currency = units.pop() if units else None

    before, credit, after = dict.fromkeys(days, Decimal(0)), dict.fromkeys(days, Decimal(0)), dict.fromkeys(days, Decimal(0))
    for when, (kind,), amount in kinds_raw:
        if when in after:
            after[when] += amount
            (credit if kind in CREDITS else before)[when] += amount
    lines = {}
    for when, key, amount in lines_raw:
        if when in before:
            lines.setdefault(key, dict.fromkeys(days, Decimal(0)))[when] += amount
    drift = max((abs(sum(v[d] for v in lines.values()) - before[d]) for d in days), default=Decimal(0))
    if drift > Decimal("0.01"):
        missing.append("the lines do not add up to the day's total on at least one day (off by up to %s)" % money(drift))

    def total(of, over):
        return sum((of[d] for d in over), Decimal(0))

    totals = {name: {"before-credits": money(total(before, over)), "credits": money(total(credit, over)),
                     "after-credits": money(total(after, over))} for name, over in (("this-month", this), ("last-month", prev))}

    # The forecast for the month's end.
    settled_this = [d for d in this if d <= complete]

    def straight(of):
        if not settled_this:
            return {"amount": None, "by": "none", "why": "no complete day yet this month"}
        return {"amount": money(total(of, settled_this) / len(settled_this) * in_month), "by": "straight-line",
                "why": "the average of %d complete days, for %d days" % (len(settled_this), in_month)}

    if today >= next_first:
        forecast = {"before-credits": {"amount": totals["this-month"]["before-credits"], "by": "actual", "why": "the month is over"},
                    "after-credits": {"amount": totals["this-month"]["after-credits"], "by": "actual", "why": "the month is over"}}
    else:
        ahead, stop = aws.run("ce", "get-cost-forecast", "--time-period", "Start=%s,End=%s" % (today, next_first),
                              "--metric", "UNBLENDED_COST", "--granularity", "MONTHLY", "--filter", NOT_CREDITS)
        if stop and stop.fault in ("signed-out", "no-access"):
            raise stop
        if stop:
            forecast = {"before-credits": straight(before)}
            unread.append({"what": "the provider's own forecast", "why": stop.error + " (a straight line stands in for it)"})
        else:
            forecast = {"before-credits": {"amount": money(total(before, this) + Decimal(ahead["Total"]["Amount"])), "by": "provider",
                                           "why": "the days so far, plus the provider's own forecast for the days left"}}
        forecast["after-credits"] = straight(after)

    whole = total(before, prev) or (Decimal(str(forecast["before-credits"]["amount"])) if forecast["before-credits"]["amount"] else None)
    monday = prev_first + dt.timedelta(days=(7 - prev_first.weekday()) % 7)
    weeks = []
    while monday + dt.timedelta(days=6) <= complete:
        weeks.append(span(monday, monday + dt.timedelta(days=6)))
        monday += dt.timedelta(days=7)

    rows = []
    for (service, usage), by_day in lines.items():
        charged_before = [d for d in prev if by_day[d]]
        usual = middle([by_day[d] for d in prev]) if charged_before else None
        recent = [by_day[d] for d in settled[-3:]]
        level, newest = middle(recent), (by_day[complete] if complete in by_day else None)
        charged = [d for d in settled if by_day[d]]

        def kept_up(amount):
            if amount is None:
                return None
            change = (amount - (usual or Decimal(0))) * in_month
            return {"amount": money(amount * in_month), "change": money(change), "share": share(change, whole)}

        rows.append({
            "line": "%s: %s" % (service, usage), "service": service, "use": usage,
            "this-month": money(total(by_day, this)), "last-month": money(total(by_day, prev)),
            "new": not charged_before, "usual-day": money(usual), "last-complete-day": money(newest), "level": money(level),
            "a-month-at-level": kept_up(level), "a-month-at-last-day": kept_up(newest),
            "weeks": [money(total(by_day, w)) for w in weeks],
            "days-charged": {"last-month": len(charged_before), "this-month": len([d for d in charged if d >= this_first])},
            "last-charged": charged[-1].isoformat() if charged else None,
            "days": [money(by_day[d]) for d in days],
        })
    rows.sort(key=lambda r: (-(r["this-month"] or 0), -(r["last-month"] or 0), r["line"]))

    doc = kit.answer(READER, a.read, rows=rows, unread=unread, missing=missing,
                     asked={"first": prev_first.isoformat(), "last": last.isoformat()},
                     covered={"first": prev_first.isoformat(), "last": last.isoformat()})
    doc.update({
        "looked-at": dict(who, region=a.region or COST_REGION, measure="unblended cost"),
        "complete-through": complete.isoformat(), "currency": currency, "total": totals, "forecast": forecast,
        "whole-bill": {"amount": money(whole), "what": "last month before credits" if total(before, prev) else "this month's forecast before credits"},
        "days": [d.isoformat() for d in days], "days-in-month": in_month,
        "weeks": [{"first": w[0].isoformat(), "last": w[-1].isoformat(), "before-credits": money(total(before, w))} for w in weeks],
        "day-totals": {"before-credits": [money(before[d]) for d in days], "after-credits": [money(after[d]) for d in days]},
        "cannot-tell": list(CANNOT_TELL),
    })
    doc["left-out"]["why"] = "a bill has no accounts to leave out"
    doc["credits"], doc["allowances"] = credits(aws, who["account"], unread), allowances(aws, unread)
    charged = aws.by_service.get("ce", 0)
    doc["cost"] = {"requests": charged, "amount": money(charged * REQUEST_PRICE), "currency": "USD",
                   "note": "The provider charges for each request to its cost interface, and again for each further page. "
                           "It states no charge for the questions about credits and allowances."}
    kit.out(doc)


def as_day(value):
    try:
        return dt.datetime.fromtimestamp(float(value), kit.UTC).date().isoformat()
    except (TypeError, ValueError):
        return str(value)[:10] if value else None


def credits(aws, account, unread):
    """The credits left, each with the day it ends, and the soonest of those days."""
    since = int((kit.now() - dt.timedelta(days=364)).timestamp())
    got, stop = aws.run("billing", "get-credits", "--account-id", str(account), "--start-date", str(since))
    out = {"left": None, "currency": None, "ends-first": None, "each": [], "plan": None}
    if stop:
        why = "the client on this machine does not know this command; a newer one does" if "Invalid choice" in stop.error else stop.error
        unread.append({"what": "the credits left and the day they end", "why": why})
    else:
        for c in got.get("credits") or []:
            left = abs(Decimal(str((c.get("remainingAmount") or {}).get("currencyAmount") or "0")))
            if left and c.get("creditStatus") != "DISABLED":
                out["each"].append({"kind": c.get("creditType"), "what": c.get("description"), "left": money(left),
                                    "currency": (c.get("remainingAmount") or {}).get("currencyCode"), "ends": as_day(c.get("endDate"))})
        currencies = {c["currency"] for c in out["each"]}
        out["left"] = money(sum(Decimal(str(c["left"])) for c in out["each"])) if len(currencies) <= 1 else None
        out["currency"] = currencies.pop() if len(currencies) == 1 else None
        out["ends-first"] = min((c["ends"] for c in out["each"] if c["ends"]), default=None)
    plan, stop = aws.run("freetier", "get-account-plan-state")
    if stop and stop.fault != "nothing-there":   # an account on no such plan is not a failed read
        unread.append({"what": "the account's free plan", "why": stop.error})
    elif plan:
        left = plan.get("accountPlanRemainingCredits") or {}
        out["plan"] = {"kind": plan.get("accountPlanType"), "state": plan.get("accountPlanStatus"),
                       "left": money(str(left["amount"])) if "amount" in left else None,
                       "currency": left.get("unit"), "ends": as_day(plan.get("accountPlanExpirationDate"))}
    return out


def allowances(aws, unread):
    """The free allowances and how far each is used. The tool gives no end day for one."""
    got, stop = aws.run("freetier", "get-free-tier-usage")
    if stop:
        unread.append({"what": "the free allowances left", "why": stop.error})
        return []
    rows = []
    for f in got.get("freeTierUsages") or []:
        limit = Decimal(str(f.get("limit") or 0))
        if limit:
            used = Decimal(str(f.get("actualUsageAmount") or 0))
            rows.append({"service": f.get("service"), "what": f.get("description"), "kind": f.get("freeTierType"), "used": money(used),
                         "by-month-end": money(str(f.get("forecastedUsageAmount") or 0)), "limit": money(limit), "unit": f.get("unit"),
                         "share-used": float(round(used / limit, 4)), "ends": None})
    return sorted(rows, key=lambda r: -r["share-used"])[:40]


def main():
    a = parse()
    read_bill(a, kit.Aws(a.region or COST_REGION, a.access or None))


if __name__ == "__main__":
    kit.run(READER, main)
