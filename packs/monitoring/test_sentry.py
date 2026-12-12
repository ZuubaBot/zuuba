"""read-sentry: the reader of production errors from Sentry.

The contract (playbooks/log-triage/readers.md): no window, no read; the token
comes from the machine and is never printed; a token that ran out and one that
may not read are different faults; an issue with no event inside the window is
dropped before anything is counted; counts inside the window are asked for
apart from counts over an issue's life, and the two are never mixed up; a crash,
a hang and an error placed in the project's own code are never dropped for
being rare; the accounts given are left out, and an empty list adds no term.

The tool is a server on the loopback address (testkit_readers); no test reaches
the real service.

  python3 -m unittest discover -s packs/monitoring -p 'test_*.py'
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit_readers as k  # noqa: E402

SCRIPT = os.path.join("read-sentry", "sentry.py")
ARGS = ("--org", "acme", "--project", "shop-web", "--project", "shop-app")
WINDOW = ("--start", "2026-11-26T04:00:00Z", "--end", "2026-11-26T10:00:00Z")
NOW = "2026-11-26T10:05:00Z"
SECRET = "sntryu_0123456789abcdef-not-a-real-token"
ORG = "/api/0/organizations/acme/"


def issue(n, title, last, born="2026-10-01T08:00:00Z", level="error", project="shop-app", **more):
    return dict({"id": str(n), "shortId": "SHOP-%d" % n, "title": title, "culprit": "somewhere(main)", "level": level,
                 "status": "unresolved", "count": "900", "userCount": 70, "firstSeen": born, "lastSeen": last,
                 "isUnhandled": False, "permalink": "the link to issue %d" % n, "project": {"slug": project},
                 "metadata": {"type": title.split(":")[0]},
                 "lifetime": {"count": "900", "userCount": 70, "firstSeen": born, "lastSeen": last}}, **more)


ISSUES = [
    issue(1, "TypeError: Cannot read property 'length' of undefined", "2026-11-26T09:00:00Z"),
    issue(2, "ApiError: Session expired for user 1234567", "2026-11-26T08:00:00Z", project="shop-web"),
    issue(3, "Error: stale", "2026-11-20T08:00:00Z"),                                  # no event inside the window
    issue(4, "ApplicationNotResponding: ANR", "2026-11-26T05:00:00Z"),                 # a hang
    issue(5, "RangeError: brand new", "2026-11-26T06:00:00Z", born="2026-11-26T06:00:00Z", isUnhandled=True),
]
COUNTS = [{"issue": "SHOP-1", "count()": 12, "count_unique(user)": 4, "last_seen()": "2026-11-26T09:00:00+00:00", "count_unique(account)": 3},
          {"issue": "SHOP-2", "count()": 300, "count_unique(user)": 41, "last_seen()": "2026-11-26T08:00:00+00:00", "count_unique(account)": 9},
          {"issue": "SHOP-4", "count()": 1, "count_unique(user)": 1, "last_seen()": "2026-11-26T05:00:00+00:00", "count_unique(account)": 1},
          {"issue": "SHOP-5", "count()": 2, "count_unique(user)": 2, "last_seen()": "2026-11-26T06:00:00+00:00", "count_unique(account)": 1}]
FRAMES = {"entries": [{"type": "exception", "data": {"values": [{"stacktrace": {"frames": [
    {"filename": "node_modules/lib/run.js", "function": "run", "lineNo": 10, "inApp": False},
    {"filename": "src/screens/Cart.tsx", "function": "render", "lineNo": 88, "inApp": True},
    {"filename": "node_modules/react/index.js", "function": "areEqual", "lineNo": 5, "inApp": False}]}}]}}]}


def tool(case, issues=ISSUES, counts=COUNTS, events_status=200, stats=None, refuse=None):
    def answer(method, path, query, body, headers):
        if refuse:
            return refuse
        if headers.get("Authorization") != "Bearer " + SECRET:
            return 401, {"detail": "Invalid token"}
        if path == ORG + "issues/":
            wanted = set(query.get("project", []))
            return 200, [i for i in issues if i["project"]["slug"] in wanted]
        if path == ORG + "events/":
            if events_status == 400 and any("account" in f for f in query["field"]):
                return 400, {"detail": "Invalid field"}
            if events_status == 403:
                return 403, {"detail": "You do not have permission to perform this action."}
            if query["field"] == ["count()"]:
                return 200, {"data": [{"count()": sum(c["count()"] for c in counts)}]}
            return 200, {"data": [{f: c[f] for f in query["field"] if f in c} for c in counts]}
        if path.endswith("/events/latest/"):
            return (200, FRAMES) if path.split("/")[-4] in ("1", "5") else (200, {"entries": []})
        if path.startswith(ORG + "issues/"):
            return 200, dict(issue(int(path.split("/")[-2]), "x", "2026-11-26T09:00:00Z"), stats=stats or {})
        return 404, {"detail": "not found"}
    return k.Server(case, answer)


class Reader(unittest.TestCase):
    def run_it(self, read, *more, server=None, token=SECRET, window=WINDOW, **env):
        self.server = server or tool(self)
        self.box = k.Box(self)
        extra = dict({"ZUUBA_SENTRY_API": self.server.url, "ZUUBA_READER_NOW": NOW}, **env)
        if token:
            extra["ZUUBA_SENTRY_TOKEN"] = token
        return self.box.run(SCRIPT, read, *ARGS, *window, *more, **extra)

    def asked(self, path):
        return [r for r in self.server.requests if r["path"] == ORG + path]


class Asking(Reader):
    def test_a_read_with_no_window_stops_before_anything_is_asked_or_looked_for(self):
        for window in (("--start", "", "--end", "2026-11-26T10:00:00Z"), ("--end", "2026-11-26T10:00:00Z"),
                       ("--start", "2026-11-26T04:00:00Z", "--end", "")):
            r = self.run_it("errors", window=window, token=None)
            self.assertEqual((r.status, r.json["fault"]), (2, "no-window"), r)
            self.assertEqual(self.server.requests, [])

    def test_the_token_comes_from_the_machine_and_is_never_printed(self):
        r = self.run_it("errors", token=None)
        self.assertEqual((r.status, r.json["fault"]), (1, "no-access"), r)
        self.assertIn("ZUUBA_SENTRY_TOKEN", r.json["error"] + r.json["fix"])
        self.assertIn("Do not put it in place of a token something else uses", r.json["fix"])
        box = k.Box(self)
        access = box.file("readers.json", '{"ZUUBA_SENTRY_TOKEN": "%s"}' % SECRET)
        r = self.run_it("errors", "--access", access, token=None)
        self.assertEqual((r.status, r.json["ok"]), (0, True), r)
        self.assertEqual({q["auth"] for q in self.server.requests}, {"Bearer " + SECRET})
        # A tool that repeats the token back in an error does not get it printed.
        echo = k.Server(self, lambda m, p, q, b, h: (500, {"detail": "bad header " + h.get("Authorization", "")}))
        r = self.run_it("errors", server=echo)
        self.assertEqual((r.status, r.json["fault"]), (1, "failed"), r)
        self.assertNotIn(SECRET, r.stdout + r.stderr)
        self.assertIn("<secret>", r.stdout)

    def test_a_token_that_ran_out_and_one_that_may_not_read_are_different_faults(self):
        r = self.run_it("errors", token="sntryu_expired")
        self.assertEqual((r.status, r.json["fault"]), (1, "signed-out"), r)
        r = self.run_it("errors", server=tool(self, refuse=(403, {"detail": "You do not have permission to perform this action."})))
        self.assertEqual((r.status, r.json["fault"]), (1, "not-allowed"), r)
        self.assertIn("uploading builds", r.json["fix"])
        r = self.run_it("errors", server=tool(self, refuse=(404, {"detail": "The requested resource does not exist"})))
        self.assertEqual((r.status, r.json["fault"]), (1, "nothing-there"), r)

    def test_asked_to_wait_it_waits_once_then_says_it_was_turned_away(self):
        r = self.run_it("errors", server=tool(self, refuse=(429, {"detail": "slow down"}, {"Retry-After": "0"})))
        self.assertEqual((r.status, r.json["fault"]), (1, "turned-away"), r)
        self.assertEqual(len(self.server.requests), 2)


class Errors(Reader):
    def test_only_what_happened_inside_the_window_comes_back(self):
        r = self.run_it("errors", "--account-tag", "account")
        self.assertEqual((r.status, r.json["ok"], r.json["unread"]), (0, True, []), r)
        self.assertEqual(sorted(x["id"] for x in r.json["rows"]), ["1", "2", "4", "5"])
        self.assertIn("1 issues were listed with no event inside the window, and dropped", r.json["missing"])
        # The exact window goes to the tool; a period of its own choosing does not.
        q = self.asked("issues/")[0]["query"]
        self.assertEqual((q["start"], q["end"], q.get("statsPeriod")), (["2026-11-26T04:00:00"], ["2026-11-26T10:00:00"], None))
        self.assertEqual(q["query"], [""])   # every status: an error muted in the tool is still an error
        self.assertEqual(sorted(q["project"]), ["shop-app", "shop-web"])

    def test_counts_inside_the_window_are_kept_apart_from_counts_over_a_whole_life(self):
        r = self.run_it("errors", "--account-tag", "account")
        one = {x["id"]: x for x in r.json["rows"]}["1"]
        self.assertEqual((one["count"], one["people"], one["accounts"]), (12, 4, 3))
        self.assertEqual((one["count-life"], one["people-life"]), (900, 70))
        self.assertEqual((one["born"], one["first"], one["last"]), ("2026-10-01T08:00:00Z", None, "2026-11-26T09:00:00+00:00"))
        self.assertEqual(one["signature"], "TypeError: Cannot read property 'length' of undefined")
        new = {x["id"]: x for x in r.json["rows"]}["5"]
        self.assertEqual(new["first"], "2026-11-26T06:00:00Z")
        q = self.asked("events/")[0]["query"]
        self.assertEqual((q["dataset"], q["start"]), (["errors"], ["2026-11-26T04:00:00"]))
        self.assertEqual(q["field"], ["issue", "count()", "count_unique(user)", "last_seen()", "count_unique(account)"])

    def test_without_the_right_to_count_events_the_rows_still_come_and_say_so(self):
        r = self.run_it("errors", server=tool(self, events_status=403))
        self.assertEqual((r.status, r.json["ok"]), (0, True), r)
        self.assertEqual([u["what"] for u in r.json["unread"]], ["counts inside the window"])
        one = {x["id"]: x for x in r.json["rows"]}["1"]
        self.assertEqual((one["count"], one["count-life"]), (None, 900))

    def test_a_tag_the_tool_will_not_count_costs_the_accounts_not_the_read(self):
        r = self.run_it("errors", "--account-tag", "account", server=tool(self, events_status=400))
        one = {x["id"]: x for x in r.json["rows"]}["1"]
        self.assertEqual((one["count"], one["accounts"]), (12, None))
        self.assertEqual([u["what"] for u in r.json["unread"]], ["distinct accounts for each error"])

    def test_a_crash_a_hang_and_an_error_in_the_projects_own_code_are_never_dropped(self):
        r = self.run_it("errors", "--max-rows", "1")
        rows = {x["id"]: x for x in r.json["rows"]}
        # 4 is a hang, 5 is unhandled, 1 is placed in the project's own code. 2 is the commonest, and the only one cut.
        self.assertEqual(sorted(rows), ["1", "4", "5"])
        self.assertTrue(rows["4"]["crash"] and rows["5"]["crash"] and not rows["1"]["crash"])
        self.assertEqual((rows["1"]["place"], rows["1"]["own-code"]), ("src/screens/Cart.tsx:88 render", True))
        self.assertEqual((rows["4"]["place"], rows["4"]["own-code"]), ("somewhere(main)", None))

    def test_the_place_is_fetched_for_the_errors_that_most_need_one(self):
        r = self.run_it("errors", "--frames", "2")
        fetched = [q["path"].split("/")[-4] for q in self.server.requests if q["path"].endswith("/events/latest/")]
        self.assertEqual(fetched, ["5", "4"])   # crashes first, the newest-born before the old
        self.assertTrue(any("fetched for 2 errors of 4" in m for m in r.json["missing"]))

    def test_it_follows_every_page(self):
        pages = {None: ISSUES[:2], "0:2:0": ISSUES[3:]}

        def answer(method, path, query, body, headers):
            if path == ORG + "issues/":
                cursor = (query.get("cursor") or [None])[0]
                nxt = 'rel="next"; results="true"; cursor="0:2:0"' if cursor is None else 'rel="next"; results="false"; cursor="0:4:0"'
                return 200, pages[cursor], {"Link": '<x>; rel="previous"; results="false"; cursor="0:0:1", <y>; ' + nxt}
            return (200, {"data": COUNTS}) if path == ORG + "events/" else (200, {"entries": []})
        r = self.run_it("errors", server=k.Server(self, answer))
        self.assertEqual(sorted(x["id"] for x in r.json["rows"]), ["1", "2", "4", "5"])
        self.assertEqual(len(self.asked("issues/")), 2)


class LeavingOut(Reader):
    def read(self, ids, *more):
        box = k.Box(self)
        return self.run_it("errors", "--leave-out", box.file("out.txt", "".join(i + "\n" for i in ids)), *more)

    def test_each_account_is_its_own_term_in_both_searches(self):
        r = self.read(["acct-1", "store 2"], "--account-tag", "account")
        self.assertEqual(r.json["left-out"], {"given": 2, "done": True, "by": ["account"], "why": ""})
        for path in ("issues/", "events/"):
            self.assertEqual(self.asked(path)[0]["query"]["query"], ['!account:acct-1 !account:"store 2"'])

    def test_an_empty_list_adds_no_term_at_all(self):
        r = self.read([], "--account-tag", "account")
        self.assertEqual((r.status, r.json["left-out"]["done"], r.json["left-out"]["why"]), (0, False, "none given"))
        self.assertEqual(self.asked("issues/")[0]["query"]["query"], [""])
        self.assertEqual(len(r.json["rows"]), 4)

    def test_with_no_tag_named_it_says_the_accounts_were_not_left_out_and_reads_on(self):
        r = self.read(["acct-1"])
        self.assertEqual((r.status, r.json["left-out"]["done"]), (0, False))
        self.assertIn("no tag", r.json["left-out"]["why"])
        self.assertEqual(len(r.json["rows"]), 4)


class Others(Reader):
    def test_the_proof_passes_on_a_quiet_window_only_if_the_wider_search_finds_something(self):
        r = self.run_it("proof")
        self.assertEqual((r.status, r.json["proved"]), (0, True), r)
        self.assertEqual({x["service"]: (x["count"], x["wider"]["count"]) for x in r.json["rows"]},
                         {"shop-web": (315, 1), "shop-app": (315, 4)})
        self.assertEqual(self.asked("issues/")[0]["query"]["statsPeriod"], ["14d"])
        r = self.run_it("proof", server=tool(self, counts=[]))
        self.assertEqual((r.json["proved"], [x["count"] for x in r.json["rows"]]), (True, [0, 0]))
        r = self.run_it("proof", server=tool(self, counts=[], issues=ISSUES[:1]))
        self.assertEqual(r.json["proved"], False)
        self.assertEqual(r.json["missing"], ["nothing at all in 14 days: shop-web"])

    def test_history_is_fourteen_days_summed_over_the_ids_given(self):
        day = 86400
        last = 1795651200   # 2026-11-26 00:00 UTC
        stats = {"30d": [[last - 20 * day, 99], [last - 13 * day, 5], [last - day, 7], [last, 2]]}
        r = self.run_it("history", "--id", "1", "--id", "5", server=tool(self, stats=stats), window=("--end", "2026-11-26T10:00:00Z"))
        self.assertEqual((r.status, len(r.json["rows"])), (0, 14), r)
        self.assertEqual(r.json["rows"][0], {"day": "2026-11-13", "count": 10})
        self.assertEqual(r.json["rows"][-2:], [{"day": "2026-11-25", "count": 14}, {"day": "2026-11-26", "count": 4}])
        self.assertEqual(r.json["complete-through"], "2026-11-25")
        r = self.run_it("history", window=("--end", "2026-11-26T10:00:00Z"))
        self.assertEqual((r.status, r.json["fault"]), (2, "bad-arguments"))

    def test_failures_are_said_to_be_unread_not_returned_as_none(self):
        r = self.run_it("failures")
        self.assertEqual((r.status, r.json["rows"]), (0, []))
        self.assertTrue(any("What the platform counted as failed" in c for c in r.json["cannot-tell"]))
        self.assertEqual(self.server.requests, [])


if __name__ == "__main__":
    unittest.main()
