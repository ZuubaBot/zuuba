"""read-aws-bill: the reader of the cloud bill from Amazon Web Services.

The contract (docs/decisions/0010-readers.md, "A bill reader returns"): the
currency; the total so far and the forecast for the month's end, each before
credits and after, saying whose forecast it is; every billed line with its
charge for each day, its usual day, its weeks and what its latest level does to
a month's bill; the credits left and the day they end; the last day whose
charges are complete; what could not be read; what the read itself cost. The
reader does every sum.

The client is a stand-in on PATH (testkit_readers); no test reaches the service.

  python3 -m unittest discover -s packs/monitoring -p 'test_*.py'
"""

import datetime as dt
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit_readers as k  # noqa: E402

SCRIPT = os.path.join("read-aws-bill", "aws_bill.py")
NOW = "2026-11-26T10:05:00Z"   # so: yesterday is the 25th, the last complete day the 24th
D = dt.date


def charges(day):
    """An invented bill: a server whose daily charge stepped up on the 21st, with one
    dear day in October and another on the last complete day; storage that never
    moves; and a queue that first appeared on 10 November."""
    server = {D(2026, 10, 15): "20.00", D(2026, 11, 24): "9.00"}.get(day, "5.00" if day >= D(2026, 11, 21) else "2.00")
    lines = {("Compute", "BoxUsage"): server, ("Storage", "GB-Month"): "1.00"}
    if day >= D(2026, 11, 10):
        lines[("Queue", "Requests")] = "0.50"
    return lines


def bill(first, after, kinds=False, unit="USD", credit="-1.00"):
    out = []
    day = first
    while day < after:
        lines = charges(day)
        if kinds:
            groups = {("Usage",): str(sum(float(v) for v in lines.values()))}
            if day >= D(2026, 11, 1):
                groups[("Credit",)] = credit
        else:
            groups = lines
        out.append({"TimePeriod": {"Start": day.isoformat(), "End": (day + dt.timedelta(days=1)).isoformat()}, "Total": {}, "Estimated": True,
                    "Groups": [{"Keys": list(key), "Metrics": {"UnblendedCost": {"Amount": v, "Unit": unit}}} for key, v in groups.items()]})
        day += dt.timedelta(days=1)
    return out


CREDITS = {"credits": [
    {"creditId": "1", "creditType": "Promotion", "description": "start-up credit", "creditStatus": "ENABLED",
     "remainingAmount": {"currencyCode": "USD", "currencyAmount": "120.50"}, "endDate": 1806451200},      # 2027-03-31
    {"creditId": "2", "creditType": "Promotion", "description": "later credit", "creditStatus": "ENABLED",
     "remainingAmount": {"currencyCode": "USD", "currencyAmount": "10.00"}, "endDate": "2027-06-30T00:00:00+00:00"},
    {"creditId": "3", "creditType": "Promotion", "description": "used up", "creditStatus": "ENABLED",
     "remainingAmount": {"currencyCode": "USD", "currencyAmount": "0.00"}, "endDate": 1798675200},
    {"creditId": "4", "creditType": "Promotion", "description": "switched off", "creditStatus": "DISABLED",
     "remainingAmount": {"currencyCode": "USD", "currencyAmount": "30.00"}, "endDate": 1798675200}]}
FREE = {"freeTierUsages": [
    {"service": "Storage", "description": "5 GB of storage", "freeTierType": "12 Months Free", "actualUsageAmount": 4.0,
     "forecastedUsageAmount": 4.8, "limit": 5.0, "unit": "GB-Mo"},
    {"service": "Queue", "description": "a million requests", "freeTierType": "Always Free", "actualUsageAmount": 1000.0,
     "forecastedUsageAmount": 1200.0, "limit": 1000000.0, "unit": "Requests"}]}
NO_PLAN = {"match": ["freetier", "get-account-plan-state"], "code": 254,
           "err": "An error occurred (ResourceNotFoundException) when calling the GetAccountPlanState operation: no plan"}


def rules(extra=(), today=D(2026, 11, 26), first=D(2026, 10, 1), **bill_args):
    half = first + dt.timedelta(days=30)
    return list(extra) + [
        k.WHO,
        {"match": ["ce", "get-cost-and-usage"], "has": ["Key=USAGE_TYPE", "--next-page-token"], "out": {"ResultsByTime": bill(half, today, **bill_args)}},
        {"match": ["ce", "get-cost-and-usage"], "has": ["Key=USAGE_TYPE"], "out": {"ResultsByTime": bill(first, half, **bill_args), "NextPageToken": "page-2"}},
        {"match": ["ce", "get-cost-and-usage"], "has": ["Key=RECORD_TYPE"], "out": {"ResultsByTime": bill(first, today, kinds=True, **bill_args)}},
        {"match": ["ce", "get-cost-forecast"], "out": {"Total": {"Amount": "30.00", "Unit": "USD"}, "ForecastResultsByTime": []}},
        {"match": ["billing", "get-credits"], "out": CREDITS},
        NO_PLAN,
        {"match": ["freetier", "get-free-tier-usage"], "out": FREE},
    ]


class Bill(unittest.TestCase):
    def read(self, *more, extra=(), now=NOW, **rule_args):
        self.box = k.Box(self, rules(extra, **rule_args))
        return self.box.run(SCRIPT, "bill", *more, ZUUBA_READER_NOW=now)

    def test_totals_before_and_after_credits_and_the_days_that_are_complete(self):
        r = self.read()
        self.assertEqual((r.status, r.json["ok"], r.json["unread"], r.json["missing"]), (0, True, [], []), r)
        self.assertEqual(r.json["currency"], "USD")
        self.assertEqual(r.json["total"]["last-month"], {"before-credits": 111.0, "credits": 0.0, "after-credits": 111.0})
        self.assertEqual(r.json["total"]["this-month"], {"before-credits": 102.0, "credits": -25.0, "after-credits": 77.0})
        self.assertEqual((r.json["covered"], r.json["complete-through"]), ({"first": "2026-10-01", "last": "2026-11-25"}, "2026-11-24"))
        self.assertEqual((len(r.json["days"]), r.json["days"][0], r.json["days"][-1], r.json["days-in-month"]), (56, "2026-10-01", "2026-11-25", 30))
        self.assertEqual(r.json["looked-at"]["account"], k.ACCOUNT)
        self.assertEqual(self.read("--settle-days", "4").json["complete-through"], "2026-11-22")

    def test_the_forecast_says_whose_it_is(self):
        r = self.read()
        # The provider forecasts the days left; the days so far are added.
        self.assertEqual((r.json["forecast"]["before-credits"]["amount"], r.json["forecast"]["before-credits"]["by"]), (132.0, "provider"))
        # After credits it is a straight line over complete days: (95.5 - 24) / 24 * 30.
        self.assertEqual((r.json["forecast"]["after-credits"]["amount"], r.json["forecast"]["after-credits"]["by"]), (89.375, "straight-line"))
        call = self.box.calls("ce", "get-cost-forecast")[0]
        self.assertEqual((self.box.option(call, "--time-period"), self.box.option(call, "--metric")),
                         ("Start=2026-11-26,End=2026-12-01", "UNBLENDED_COST"))
        self.assertIn('"Credit", "Refund"', self.box.option(call, "--filter"))

    def test_with_no_forecast_from_the_provider_a_straight_line_stands_in_and_says_so(self):
        for err in ("An error occurred (DataUnavailableException) when calling the GetCostForecast operation: The requested data is unavailable.",
                    "An error occurred (AccessDeniedException) when calling the GetCostForecast operation: not authorized to perform ce:GetCostForecast"):
            r = self.read(extra=[{"match": ["ce", "get-cost-forecast"], "code": 254, "err": err}])
            self.assertEqual(r.status, 0, r)
            # 95.5 over 24 complete days, for 30 days.
            self.assertEqual((r.json["forecast"]["before-credits"]["amount"], r.json["forecast"]["before-credits"]["by"]), (119.375, "straight-line"))
            self.assertEqual([u["what"] for u in r.json["unread"]], ["the provider's own forecast"])

    def test_early_in_a_month_and_after_its_end_the_forecast_is_what_can_honestly_be_said(self):
        r = self.read(now="2026-11-02T08:00:00Z", extra=[{"match": ["ce", "get-cost-forecast"], "code": 254, "err": "DataUnavailableException"}],
                      today=D(2026, 11, 2))
        self.assertEqual((r.json["forecast"]["before-credits"]["amount"], r.json["forecast"]["before-credits"]["by"]), (None, "none"))
        self.assertEqual(r.json["complete-through"], "2026-10-31")
        r = self.read(now="2026-12-01T08:00:00Z", today=D(2026, 12, 1), first=D(2026, 10, 1))
        self.assertEqual(r.json["covered"], {"first": "2026-10-01", "last": "2026-11-30"})
        self.assertEqual((r.json["forecast"]["before-credits"]["by"], r.json["forecast"]["after-credits"]["by"]), ("actual", "actual"))
        self.assertEqual(self.box.calls("ce", "get-cost-forecast"), [])

    def test_every_line_has_its_days_its_usual_day_its_weeks_and_what_its_level_does_to_a_month(self):
        r = self.read()
        lines = {x["line"]: x for x in r.json["rows"]}
        self.assertEqual([x["line"] for x in r.json["rows"]], ["Compute: BoxUsage", "Storage: GB-Month", "Queue: Requests"])
        server = lines["Compute: BoxUsage"]
        self.assertEqual((server["this-month"], server["last-month"], server["usual-day"], server["last-complete-day"], server["level"]),
                         (69.0, 80.0, 2.0, 9.0, 5.0))
        # The usual day is the middle value, so one dear day in October does not move it. The level is the middle
        # of the last three complete days, so one dear day does not move that either.
        # Kept up for a month the new level adds (5 - 2) x 30 = 90, against last month's whole bill of 111.
        self.assertEqual(server["a-month-at-level"], {"amount": 150.0, "change": 90.0, "share": 0.8108})
        # The last complete day alone, kept up: (9 - 2) x 30 = 210.
        self.assertEqual(server["a-month-at-last-day"], {"amount": 270.0, "change": 210.0, "share": 1.8919})
        self.assertEqual((len(server["days"]), server["days"][0], server["days"][-1]), (56, 2.0, 5.0))
        self.assertEqual((server["new"], server["days-charged"], server["last-charged"]), (False, {"last-month": 31, "this-month": 24}, "2026-11-24"))
        self.assertEqual(r.json["whole-bill"], {"amount": 111.0, "what": "last month before credits"})
        # Whole weeks, Monday to Sunday, that ended on or before the last complete day.
        self.assertEqual((len(r.json["weeks"]), r.json["weeks"][0], r.json["weeks"][-1]),
                         (7, {"first": "2026-10-05", "last": "2026-10-11", "before-credits": 21.0},
                          {"first": "2026-11-16", "last": "2026-11-22", "before-credits": 30.5}))
        self.assertEqual((server["weeks"][0], server["weeks"][-1]), (14.0, 20.0))
        steady = lines["Storage: GB-Month"]
        self.assertEqual(steady["a-month-at-level"], {"amount": 30.0, "change": 0.0, "share": 0.0})

    def test_a_line_that_was_not_on_last_months_bill_is_marked_new(self):
        queue = {x["line"]: x for x in self.read().json["rows"]}["Queue: Requests"]
        self.assertEqual((queue["new"], queue["usual-day"], queue["last-month"], queue["days-charged"]),
                         (True, None, 0.0, {"last-month": 0, "this-month": 15}))
        self.assertEqual(queue["a-month-at-level"], {"amount": 15.0, "change": 15.0, "share": 0.1351})

    def test_the_lines_are_asked_for_before_credits_and_every_page_is_followed_and_paid_for(self):
        r = self.read("--region", "eu-west-1")
        asked = self.box.calls("ce", "get-cost-and-usage")
        self.assertEqual(len(asked), 3)
        lines = asked[0]
        self.assertEqual((self.box.option(lines, "--time-period"), self.box.option(lines, "--granularity"), self.box.option(lines, "--metrics")),
                         ("Start=2026-10-01,End=2026-11-26", "DAILY", "UnblendedCost"))
        self.assertEqual(json.loads(self.box.option(lines, "--filter")), {"Not": {"Dimensions": {"Key": "RECORD_TYPE", "Values": ["Credit", "Refund"]}}})
        self.assertEqual(self.box.option(asked[1], "--next-page-token"), "page-2")
        self.assertNotIn("--filter", asked[2]["args"])
        # Three questions about costs and one forecast, at the provider's price for each.
        self.assertEqual((r.json["cost"]["requests"], r.json["cost"]["amount"], r.json["cost"]["currency"]), (4, 0.04, "USD"))
        self.assertEqual({self.box.option(c, "--region") for c in self.box.calls()}, {"eu-west-1"})
        # Asked nothing, the script asks the one region the provider's cost interface lives in.
        self.read()
        self.assertEqual(self.box.option(self.box.calls()[-1], "--region"), "us-east-1")

    def test_the_credits_left_and_the_day_they_end(self):
        r = self.read()
        self.assertEqual((r.json["credits"]["left"], r.json["credits"]["currency"], r.json["credits"]["ends-first"]), (130.5, "USD", "2027-03-31"))
        self.assertEqual([(c["what"], c["left"], c["ends"]) for c in r.json["credits"]["each"]],
                         [("start-up credit", 120.5, "2027-03-31"), ("later credit", 10.0, "2027-06-30")])
        call = self.box.calls("billing", "get-credits")[0]
        self.assertEqual(self.box.option(call, "--account-id"), k.ACCOUNT)
        self.assertRegex(self.box.option(call, "--start-date"), r"^\d{10}$")
        self.assertEqual(r.json["allowances"][0], {"service": "Storage", "what": "5 GB of storage", "kind": "12 Months Free", "used": 4.0,
                                                   "by-month-end": 4.8, "limit": 5.0, "unit": "GB-Mo", "share-used": 0.8, "ends": None})

    def test_credits_that_cannot_be_read_are_said_and_the_bill_still_comes_back(self):
        old = {"match": ["billing"], "code": 252, "err": "aws: [ERROR]: argument command: Invalid choice, valid choices are: ..."}
        r = self.read(extra=[old])
        self.assertEqual((r.status, r.json["credits"]["left"], r.json["total"]["this-month"]["before-credits"]), (0, None, 102.0))
        self.assertEqual(r.json["unread"], [{"what": "the credits left and the day they end",
                                             "why": "the client on this machine does not know this command; a newer one does"}])
        denied = {"match": ["freetier", "get-free-tier-usage"], "code": 254, "err": "An error occurred (AccessDeniedException): not authorized"}
        r = self.read(extra=[denied])
        self.assertEqual([u["what"] for u in r.json["unread"]], ["the free allowances left"])

    def test_a_bill_that_cannot_be_reached_is_a_failure_with_its_own_fault(self):
        for err, code, fault in (("An error occurred (AccessDeniedException) when calling the GetCostAndUsage operation: User not enabled for cost explorer access", 254, "not-allowed"),
                                 ("An error occurred (ExpiredTokenException) when calling the GetCostAndUsage operation: The security token included in the request is expired", 254, "signed-out"),
                                 ("You must specify a region. You can also configure your region by running \"aws configure\".", 253, "no-region")):
            r = self.read(extra=[{"match": ["ce"], "code": code, "err": err}])
            self.assertEqual((r.status, r.json["ok"], r.json["fault"]), (1, False, fault), r)

    def test_nothing_is_added_across_currencies_and_lines_that_do_not_add_up_are_said(self):
        mixed = {"match": ["ce", "get-cost-and-usage"], "has": ["Key=RECORD_TYPE"],
                 "out": {"ResultsByTime": bill(D(2026, 10, 1), D(2026, 11, 26), kinds=True, unit="EUR")}}
        r = self.read(extra=[mixed])
        self.assertEqual((r.status, r.json["fault"]), (1, "failed"), r)
        short = {"match": ["ce", "get-cost-and-usage"], "has": ["Key=USAGE_TYPE", "--next-page-token"], "out": {"ResultsByTime": []}}
        r = self.read(extra=[short])
        self.assertTrue(any("do not add up" in m for m in r.json["missing"]), r.json["missing"])


if __name__ == "__main__":
    unittest.main()
