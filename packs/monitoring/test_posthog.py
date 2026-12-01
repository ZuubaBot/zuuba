"""read-posthog: the reader of product usage from PostHog.

The contract (docs/decisions/0010-readers.md, "The same seam"): no period, no
read; the key comes from the machine and is never printed; counts come back,
never a share alone, by kind of user; a flow gives how many reached each step,
in order; each thing measured has its first and last day; what was left out is
said, with how many accounts that was; an empty list leaves out nobody; nothing
from outside is ever pasted into the text of a query; every query names its
own limit, because the tool's silent one is a hundred rows.

The tool is a server on the loopback address (testkit_readers); no test reaches
the real service.

  python3 -m unittest discover -s packs/monitoring -p 'test_*.py'
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit_readers as k  # noqa: E402

SCRIPT = os.path.join("read-posthog", "posthog.py")
ARGS = ("--project", "4242", "--first", "2026-11-02", "--last", "2026-11-22")
NOW = "2026-11-26T10:05:00Z"
SECRET = "phx_0123456789abcdef-not-a-real-key"
PATH = "/api/projects/4242/query/"


def tool(case, flow=(), totals=(), kinds=(), seen=(), left=(3, 5, 40), more=False, refuse=None):
    def answer(method, path, query, body, headers):
        if refuse:
            return refuse
        if headers.get("Authorization") != "Bearer " + SECRET:
            return 401, {"type": "authentication_error", "code": "invalid_personal_api_key", "detail": "Invalid Personal API key."}
        if method != "POST" or path != PATH:
            return 404, {"detail": "Not found."}
        sql = body["query"]["query"]
        if "windowFunnel" in sql:
            return 200, {"columns": ["kind", "reached", "people"], "results": [list(r) for r in flow]}
        if sql.endswith("limit 1"):
            return 200, {"columns": ["accounts", "people", "times"], "results": [list(left)]}
        if " as thing" in sql:
            return 200, {"columns": ["thing", "people", "accounts", "times", "first", "last"], "results": [list(r) for r in seen], "hasMore": more}
        cols = (["act"] if "event as act" in sql else []) + (["kind"] if " as kind" in sql else []) + ["people", "accounts", "times", "first", "last"]
        rows = kinds if " as kind" in sql else totals
        return 200, {"columns": cols, "results": [list(r)[-len(cols):] for r in rows]}
    return k.Server(case, answer)


class Reader(unittest.TestCase):
    def run_it(self, read, *more, server=None, key=SECRET, args=ARGS, **env):
        self.server = server or tool(self)
        self.box = k.Box(self)
        extra = dict({"ZUUBA_POSTHOG_API": self.server.url, "ZUUBA_READER_NOW": NOW}, **env)
        if key:
            extra["ZUUBA_POSTHOG_KEY"] = key
        return self.box.run(SCRIPT, read, *args, *more, **extra)

    def queries(self):
        return [r["body"]["query"] for r in self.server.requests]


class Asking(Reader):
    def test_a_read_with_no_period_stops_before_anything_is_asked_or_looked_for(self):
        for args in (("--project", "4242", "--last", "2026-11-22"), ("--project", "4242", "--first", "2026-11-02", "--last", ""),
                     ("--project", "4242", "--first", "2026-11-22", "--last", "2026-11-02")):
            r = self.run_it("seen", args=args, key=None)
            self.assertEqual((r.status, r.json["fault"]), (2, "no-window"), r)
            self.assertEqual(self.server.requests, [])

    def test_the_key_comes_from_the_machine_and_is_never_printed(self):
        r = self.run_it("seen", key=None)
        self.assertEqual((r.status, r.json["fault"]), (1, "no-access"), r)
        self.assertIn("ZUUBA_POSTHOG_KEY", r.json["error"])
        self.assertIn("Never keep a key in a file of the repository", r.json["fix"])
        access = k.Box(self).file("readers.json", '{"ZUUBA_POSTHOG_KEY": "%s"}' % SECRET)
        r = self.run_it("seen", "--access", access, key=None)
        self.assertEqual((r.status, r.json["ok"]), (0, True), r)
        echo = k.Server(self, lambda m, p, q, b, h: (500, {"detail": "saw " + h.get("Authorization", "")}))
        r = self.run_it("seen", server=echo)
        self.assertEqual((r.status, r.json["fault"]), (1, "failed"), r)
        self.assertNotIn(SECRET, r.stdout + r.stderr)

    def test_each_refusal_is_its_own_fault(self):
        for refuse, fault in (((401, {"detail": "Invalid Personal API key."}), "signed-out"),
                              ((403, {"detail": "API key missing required scope 'query:read'"}), "not-allowed"),
                              ((404, {"detail": "Not found."}), "nothing-there"),
                              ((429, {"code": "api_queries_budget_exceeded"}, {"Retry-After": "0"}), "turned-away"),
                              ((400, {"detail": "Unsupported function"}), "failed")):
            r = self.run_it("seen", server=tool(self, refuse=refuse))
            self.assertEqual((r.status, r.json["fault"]), (1, fault), r)
        self.assertIn("query:read", self.run_it("seen", server=tool(self, refuse=(403, {"detail": "missing scope 'query:read'"}))).json["error"])

    def test_nothing_from_outside_is_pasted_into_the_text_of_a_query(self):
        listed = k.Box(self).file("out.txt", "acct'); drop--\nacct-2\n")
        r = self.run_it("acts", "--act", "it's done", "--act", "order_placed", "--account", "event:account_id", "--kind", "person:role",
                        "--only", "event:env=production", "--leave-out", listed)
        self.assertEqual(r.status, 0, r)
        for q in self.queries():
            for outside in ("it's done", "order_placed", "drop--", "acct-2", "production", "2026-11-02"):
                self.assertNotIn(outside, q["query"])
            self.assertEqual(set(re.findall(r"\{(v\d+)\}", q["query"])), set(q["values"]))
            self.assertEqual(q["kind"], "HogQLQuery")
        self.assertIn("it's done", self.queries()[0]["values"].values())
        self.assertEqual(self.server.requests[0]["body"]["refresh"], "force_blocking")
        # A property's name cannot be passed beside the query, so it is checked instead.
        for bad in ("event:x') or 1=1 --", "person:a\\b", "table:x", "group:9"):
            r = self.run_it("acts", "--act", "a", "--account", bad)
            self.assertEqual((r.status, r.json["fault"]), (2, "bad-arguments"), bad)

    def test_every_query_names_its_own_limit_and_its_period(self):
        listed = k.Box(self).file("out.txt", "acct-1\n")
        one = tool(self, totals=Counts.TOTALS)   # one stand-in for all four reads, so that every query is looked at
        for read in (("acts", "--act", "a", "--account", "group:0", "--kind", "person:role", "--leave-out", listed),
                     ("reach", "--act", "a", "--act", "b", "--kind", "person:role"),
                     ("flow", "--step", "a", "--step", "b", "--within-days", "7"), ("seen",)):
            self.assertEqual(self.run_it(*read, server=one).status, 0, read)
        self.assertEqual(len(self.queries()), 3 + 2 + 1 + 1)
        for q in self.queries():
            self.assertRegex(q["query"], r"limit \d+$")
            self.assertIn("timestamp >= toDateTime({v0}) and timestamp < toDateTime({v1})", q["query"])
            self.assertEqual((q["values"]["v0"], q["values"]["v1"]), ("2026-11-02 00:00:00", "2026-11-23 00:00:00"))


class Counts(Reader):
    TOTALS = [("order_placed", 40, 12, 95, "2026-11-02", "2026-11-22")]
    KINDS = [("order_placed", "owner", 10, 9, 30, "2026-11-02", "2026-11-22"), ("order_placed", "staff", 28, 11, 60, "2026-11-03", "2026-11-22"),
             ("order_placed", "unknown", 2, 0, 5, "2026-11-09", "2026-11-09")]

    def test_each_act_comes_back_as_counts_by_kind_of_user(self):
        r = self.run_it("acts", "--act", "order_placed", "--act", "refund_asked", "--account", "event:account_id", "--kind", "person:role",
                        server=tool(self, totals=self.TOTALS, kinds=self.KINDS))
        self.assertEqual((r.status, r.json["ok"]), (0, True), r)
        placed, refund = r.json["rows"]
        self.assertEqual((placed["act"], placed["people"], placed["accounts"], placed["times"]), ("order_placed", 40, 12, 95))
        self.assertEqual((placed["first-seen"], placed["last-seen"], placed["seen"]), ("2026-11-02", "2026-11-22", True))
        self.assertEqual([(x["kind"], x["people"], x["accounts"]) for x in placed["by-kind"]], [("owner", 10, 9), ("staff", 28, 11), ("unknown", 2, 0)])
        # An act with no event is a row of noughts that says it may not be measured, never a missing row.
        self.assertEqual((refund["act"], refund["people"], refund["times"], refund["seen"]), ("refund_asked", 0, 0, False))
        self.assertEqual(r.json["missing"], ["no event at all in the period for: refund_asked (it may not be measured)"])
        self.assertIn("person.properties.role", self.queries()[1]["query"])
        self.assertIn("uniqExact(toString(properties.account_id))", self.queries()[0]["query"])

    def test_reach_counts_the_acts_of_one_part_together(self):
        r = self.run_it("reach", "--act", "cart_opened", "--act", "order_placed", "--account", "group:0",
                        server=tool(self, totals=[(55, 14, 130, "2026-11-02", "2026-11-22")]))
        self.assertEqual(len(r.json["rows"]), 1)
        row = r.json["rows"][0]
        self.assertEqual((row["part"], row["people"], row["accounts"]), ("cart_opened + order_placed", 55, 14))
        self.assertNotIn("group by", self.queries()[0]["query"])
        self.assertIn("uniqExact(toString($group_0))", self.queries()[0]["query"])

    def test_the_period_covered_and_the_last_complete_day_are_said(self):
        r = self.run_it("seen", args=("--project", "4242", "--first", "2026-11-20", "--last", "2026-11-30"))
        self.assertEqual(r.json["asked"], {"first": "2026-11-20", "last": "2026-11-30"})
        self.assertEqual((r.json["covered"]["last"], r.json["complete-through"]), ("2026-11-26", "2026-11-25"))
        r = self.run_it("seen", "--timezone", "Pacific/Auckland", args=("--project", "4242", "--first", "2026-11-20", "--last", "2026-11-30"),
                        ZUUBA_READER_NOW="2026-11-26T12:30:00Z")
        self.assertEqual(r.json["complete-through"], "2026-11-26")   # it is already the 27th there
        r = self.run_it("seen")
        self.assertEqual(r.json["complete-through"], "2026-11-22")


class LeavingOut(Reader):
    def read(self, ids, *more):
        listed = k.Box(self).file("out.txt", "".join(i + "\n" for i in ids))
        return self.run_it("acts", "--act", "order_placed", "--leave-out", listed, *more, server=tool(self, totals=Counts.TOTALS))

    def test_the_accounts_given_are_left_out_and_how_many_that_was_is_said(self):
        r = self.read(["acct-1", "acct-2"], "--account", "event:account_id")
        self.assertEqual(r.json["left-out"], {"given": 2, "done": True, "by": ["event:account_id"], "why": "",
                                              "accounts": 3, "people": 5, "times": 40})
        counting, saying = self.queries()
        # An event that names no account is kept.
        self.assertIn("coalesce(toString(properties.account_id), '') not in ({v2}, {v3})", counting["query"])
        self.assertEqual((counting["values"]["v2"], counting["values"]["v3"]), ("acct-1", "acct-2"))
        self.assertIn("toString(properties.account_id) in ({v2}, {v3})", saying["query"])
        self.assertNotIn("not in", saying["query"])

    def test_an_empty_list_leaves_out_nobody_and_asks_nothing_more(self):
        r = self.read([], "--account", "event:account_id")
        self.assertEqual((r.status, r.json["left-out"]), (0, {"given": 0, "done": False, "by": [], "why": "none given"}))
        self.assertEqual(len(self.queries()), 1)
        self.assertNotIn("not in", self.queries()[0]["query"])
        self.assertEqual(r.json["rows"][0]["people"], 40)

    def test_accounts_that_could_not_be_left_out_are_said_so_and_the_read_goes_on(self):
        r = self.read(["acct-1"])
        self.assertEqual((r.status, r.json["left-out"]["done"]), (0, False))
        self.assertIn("nothing that names the account", r.json["left-out"]["why"])
        self.assertEqual(r.json["rows"][0]["people"], 40)


class Flow(Reader):
    FLOW = [("owner", 1, 10), ("owner", 2, 6), ("owner", 3, 4), ("staff", 1, 30), ("staff", 3, 5)]

    def test_each_step_counts_everyone_who_got_that_far_in_order(self):
        r = self.run_it("flow", "--step", "cart_opened", "--step", "address_given", "--step", "order_placed", "--within-days", "3",
                        "--kind", "person:role", server=tool(self, flow=self.FLOW))
        self.assertEqual((r.status, r.json["ok"]), (0, True), r)
        self.assertEqual([(x["step"], x["act"], x["people"], x["lost"]) for x in r.json["rows"]],
                         [(1, "cart_opened", 55, None), (2, "address_given", 15, 40), (3, "order_placed", 9, 6)])
        self.assertEqual(r.json["rows"][1]["by-kind"], [{"kind": "owner", "people": 10}, {"kind": "staff", "people": 5}])
        self.assertEqual(r.json["loses-most"], 2)
        q = self.queries()[0]
        self.assertIn("windowFunnel(259200)(toDateTime(timestamp), event = {v2}, event = {v3}, event = {v4})", q["query"])
        self.assertEqual([q["values"][v] for v in ("v2", "v3", "v4")], ["cart_opened", "address_given", "order_placed"])

    def test_a_flow_nobody_began_is_said_to_be_possibly_unmeasured(self):
        r = self.run_it("flow", "--step", "a", "--step", "b", "--within-days", "1")
        self.assertEqual([x["people"] for x in r.json["rows"]], [0, 0])
        self.assertEqual((r.json["loses-most"], r.json["missing"]), (None, ["nobody began the flow in the period: its first step may not be measured"]))
        r = self.run_it("flow", "--step", "a", "--within-days", "1")
        self.assertEqual((r.status, r.json["fault"]), (2, "bad-arguments"))


class Seen(Reader):
    SEEN = [("order_placed", 40, None, 95, "2026-11-02", "2026-11-22"), ("cart_opened", 55, None, 130, "2026-11-15", "2026-11-22")]

    def test_each_thing_measured_has_its_first_and_last_day(self):
        r = self.run_it("seen", "--act", "order_placed", "--act", "refund_asked", server=tool(self, seen=self.SEEN[:1]))
        self.assertEqual(r.json["rows"], [{"thing": "order_placed", "people": 40, "accounts": None, "times": 95,
                                           "first-seen": "2026-11-02", "last-seen": "2026-11-22"}])
        self.assertEqual(r.json["missing"], ["never seen in the period: refund_asked"])

    def test_more_rows_than_one_read_returns_is_said(self):
        r = self.run_it("seen", server=tool(self, seen=self.SEEN, more=True))
        self.assertEqual([u["what"] for u in r.json["unread"]], ["every row"])
        r = self.run_it("seen", server=tool(self, seen=self.SEEN))
        self.assertEqual((r.json["unread"], len(r.json["rows"])), ([], 2))


if __name__ == "__main__":
    unittest.main()
