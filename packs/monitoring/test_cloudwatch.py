"""read-cloudwatch: the reader of production errors from Amazon CloudWatch.

The contract (playbooks/log-triage/readers.md): a read with no window or no
region stops before the tool is asked; nothing where the profile points is a
failure, never an empty answer; the proof read uses the same kinds of filter as
the error read and says whether each matched; errors come back grouped, inside
the window, with a crash never dropped for being rare; the accounts given are
left out by every field named, and an empty list adds no filter at all; what the
platform counted as failed is read from its counts, not its logs; a refusal
says whether the sign-in ran out or lacks the right.

The client is a stand-in on PATH (testkit_readers); no test reaches the service.

  python3 -m unittest discover -s packs/monitoring -p 'test_*.py'
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit_readers as k  # noqa: E402

SCRIPT = os.path.join("read-cloudwatch", "cloudwatch.py")
API, WEB = "/shop/production/api", "/shop/production/web"
MAILER, SWEEPER = "/aws/lambda/shop-production-mailer", "/aws/lambda/shop-production-sweeper"
WINDOW = ("--start", "2026-11-26T04:00:00Z", "--end", "2026-11-26T10:00:00Z")
NOW = "2026-11-26T10:05:00Z"
ARGS = ("--region", "eu-west-1", "--groups", "/shop/production/", "--groups", "/aws/lambda/shop-production-",
        "--structured", "/shop/production/") + WINDOW
ACCOUNT = k.ACCOUNT
T1, T2 = "%d000" % 1795665600, "%d000" % 1795669200   # 2026-11-26 04:00 and 05:00 UTC, in milliseconds


def row(**fields):
    return [{"field": key.replace("_at_", "@"), "value": str(value)} for key, value in fields.items()]


def done(*rows, matched=None):
    return {"status": "Complete", "results": list(rows),
            "statistics": {"recordsMatched": float(matched if matched is not None else len(rows)),
                           "recordsScanned": 500.0, "bytesScanned": 2048.0}}


def rules(results=None, extra=()):
    """The stand-in's answers: two servers that log JSON, two functions that log text."""
    results = dict({
        "q-levels": done(row(_at_log=ACCOUNT + ":" + API, level="info", n=900), row(_at_log=ACCOUNT + ":" + API, level="warn", n=40),
                         row(_at_log=ACCOUNT + ":" + WEB, level="info", n=300)),
        "q-refused": done(row(_at_log=ACCOUNT + ":" + API, statusCode=401, n=31)),
        "q-proof-text": done(row(_at_log=ACCOUNT + ":" + MAILER, n=120), row(_at_log=ACCOUNT + ":" + SWEEPER, n=48)),
        "q-errors": done(
            row(_at_log=ACCOUNT + ":" + API, level="error", message="charge 4411223344 failed for order 9f8b6c1e-1111-4222-8333-4444aaaa6666",
                n=3, accounts=2, first=T1, last=T2, sample='{"level":"error","message":"charge 4411223344 failed"}'),
            row(_at_log=ACCOUNT + ":" + API, level="error", message="charge 5511223344 failed for order 0a0b0c0d-1111-4222-8333-4444aaaa6666",
                n=2, accounts=1, first=T2, last=T2, sample='{"level":"error","message":"charge 5511223344 failed"}'),
            row(_at_log=ACCOUNT + ":" + WEB, level="warn", message="session refused", n=7, accounts=5, first=T1, last=T2, sample="{}")),
        "q-5xx": done(row(_at_log=ACCOUNT + ":" + API, statusCode=502, n=4, accounts=3, first=T1, last=T2, sample="{}")),
        "q-text": done(row(ms=T1, _at_log=ACCOUNT + ":" + MAILER, _at_message="[ERROR] 2026-11-26T04:00:01Z could not send to queue 7781234567"),
                       row(ms=T2, _at_log=ACCOUNT + ":" + MAILER, _at_message="[ERROR] 2026-11-26T05:00:01Z could not send to queue 7789999999"),
                       row(ms=T2, _at_log=ACCOUNT + ":" + SWEEPER, _at_message="REPORT RequestId: 0a0b0c0d-1111-4222-8333-4444aaaa6666 Status: timeout")),
        "q-history": done(row(day="2026-11-25", n=6), row(day="2026-11-26", n=2)),
    }, **(results or {}))
    listing = [
        {"match": ["logs", "describe-log-groups"], "has": ["/shop/production/"],
         "out": {"logGroups": [{"logGroupName": API, "logGroupClass": "STANDARD"}, {"logGroupName": WEB, "logGroupClass": "STANDARD"}]}},
        {"match": ["logs", "describe-log-groups"], "has": ["/aws/lambda/shop-production-"],
         "out": {"logGroups": [{"logGroupName": MAILER}, {"logGroupName": SWEEPER}]}},
        {"match": ["logs", "describe-log-groups"], "out": {"logGroups": []}},
    ]
    starts = [("ispresent(level) | stats", "q-levels"), (">= 400", "q-refused"), ("like /[a-zA-Z]/", "q-proof-text"),
              ('level in ["error"', "q-errors"), (">= 500", "q-5xx"), ("like /error/", "q-text"), ("formatDate", "q-history")]
    return (list(extra) + [k.WHO] + listing
            + [{"match": ["logs", "start-query"], "has": [text], "out": {"queryId": qid}} for text, qid in starts]
            + [{"match": ["logs", "get-query-results"], "has": [qid], **(answer if "seq" in answer else {"out": answer})}
               for qid, answer in results.items()]
            + [{"match": ["logs", "stop-query"], "out": {"success": True}}])


def query(box, text):
    """The query string of the one start-query call that holds `text`."""
    found = [box.option(c, "--query-string") for c in box.calls("logs", "start-query") if text in "\n".join(c["args"])]
    assert len(found) == 1, found
    return found[0]


class Asking(unittest.TestCase):
    def test_a_read_with_no_window_stops_before_the_tool_is_asked(self):
        box = k.Box(self, rules())
        end = ("--end", "2026-11-26T10:00:00Z")
        for window in (("--start", "") + end, ("--start", "2026-11-26T04:00:00Z", "--end", ""), end,
                       ("--start", "2026-11-26T04:00:00") + end, ("--start", "2026-11-26T11:00:00Z") + end):
            r = box.run(SCRIPT, "errors", *ARGS[:-4], *window)
            self.assertEqual((r.status, r.json["ok"], r.json["fault"]), (2, False, "no-window"), window)
        self.assertEqual(box.calls(), [])

    def test_the_region_must_be_given_and_goes_on_every_call(self):
        box = k.Box(self, rules())
        r = box.run(SCRIPT, "errors", "--groups", "/shop/production/", *WINDOW)
        self.assertEqual((r.status, r.json["fault"]), (2, "bad-arguments"), r)
        self.assertEqual(box.calls(), [])
        box.run(SCRIPT, "errors", *ARGS, ZUUBA_READER_NOW=NOW)
        self.assertTrue(box.calls())
        for call in box.calls():
            self.assertEqual(box.option(call, "--region"), "eu-west-1", call)
            self.assertEqual(call["pager"], "")

    def test_nothing_where_the_profile_points_is_a_failure_never_an_empty_answer(self):
        box = k.Box(self, rules())
        r = box.run(SCRIPT, "errors", "--region", "eu-west-1", "--groups", "/nothing/here/", *WINDOW)
        self.assertEqual((r.status, r.json["ok"], r.json["fault"]), (1, False, "nothing-there"), r)
        self.assertEqual(box.calls("logs", "start-query"), [])

    def test_a_sign_in_that_ran_out_and_one_without_the_right_are_told_apart(self):
        expired = {"match": ["sts"], "code": 254,
                   "err": "An error occurred (ExpiredToken) when calling the GetCallerIdentity operation: The security token included in the request is expired"}
        r = k.Box(self, rules(extra=[expired])).run(SCRIPT, "proof", *ARGS)
        self.assertEqual((r.status, r.json["fault"]), (1, "signed-out"), r)
        denied = {"match": ["logs", "describe-log-groups"], "code": 254,
                  "err": "An error occurred (AccessDeniedException) when calling the DescribeLogGroups operation: not authorized to perform logs:DescribeLogGroups"}
        r = k.Box(self, rules(extra=[denied])).run(SCRIPT, "proof", *ARGS)
        self.assertEqual((r.status, r.json["fault"]), (1, "not-allowed"), r)
        self.assertIn("Do not swap in a sign-in that something else uses", r.json["fix"])
        none = {"match": ["sts"], "code": 253, "err": "Unable to locate credentials. You can configure credentials by running \"aws configure\"."}
        r = k.Box(self, rules(extra=[none])).run(SCRIPT, "proof", *ARGS)
        self.assertEqual((r.status, r.json["fault"]), (1, "no-access"), r)

    def test_the_clients_profile_comes_from_the_environment_or_the_machines_access_file(self):
        box = k.Box(self, rules())
        access = box.file("readers.json", '{"AWS_PROFILE": "reader-only"}')
        box.run(SCRIPT, "proof", *ARGS, "--access", access, ZUUBA_READER_NOW=NOW)
        self.assertEqual({c["profile"] for c in box.calls()}, {"reader-only"})
        box = k.Box(self, rules())
        box.run(SCRIPT, "proof", *ARGS, "--access", access, AWS_PROFILE="from-the-shell", ZUUBA_READER_NOW=NOW)
        self.assertEqual({c["profile"] for c in box.calls()}, {"from-the-shell"})
        loose = box.file("loose.json", '{"AWS_PROFILE": "reader-only"}', mode=0o644)
        r = box.run(SCRIPT, "proof", *ARGS, "--access", loose)
        self.assertEqual((r.status, r.json["fault"]), (1, "no-access"), r)


class Proof(unittest.TestCase):
    def test_it_passes_only_when_every_kind_of_filter_matched_something(self):
        box = k.Box(self, rules())
        r = box.run(SCRIPT, "proof", *ARGS, "--status-field", "statusCode", ZUUBA_READER_NOW=NOW)
        self.assertEqual((r.status, r.json["ok"], r.json["proved"]), (0, True, True), r)
        counts = {(x["service"], x["what"]): x["count"] for x in r.json["rows"]}
        self.assertEqual(counts[(API, "lines with a level")], 940)
        self.assertEqual(counts[(API, "requests that were refused")], 31)
        self.assertEqual(counts[(SWEEPER, "lines of text")], 48)
        self.assertEqual(r.json["looked-at"]["account"], k.ACCOUNT)
        self.assertEqual(r.json["cost"]["scanned-bytes"], 3 * 2048)
        # The same kinds of filter as the error read: the level field, the status field, a pattern on the text.
        self.assertIn("ispresent(level)", query(box, "ispresent(level) | stats"))
        self.assertIn("@message like /", query(box, "like /[a-zA-Z]/"))

    def test_a_filter_that_matched_nothing_fails_the_proof_whatever_the_others_found(self):
        for empty in ("q-levels", "q-proof-text", "q-refused"):
            box = k.Box(self, rules({empty: done()}))
            r = box.run(SCRIPT, "proof", *ARGS, "--status-field", "statusCode", ZUUBA_READER_NOW=NOW)
            self.assertEqual((r.status, r.json["proved"]), (0, False), empty)

    def test_it_says_what_it_expected_and_did_not_find(self):
        box = k.Box(self, rules())
        r = box.run(SCRIPT, "proof", *ARGS, "--expect", "6", "--groups", "/not/there/", ZUUBA_READER_NOW=NOW)
        self.assertIn("4 log groups found, at least 6 expected", r.json["missing"])
        self.assertIn("no log group begins with /not/there/", r.json["missing"])
        box = k.Box(self, rules({"q-proof-text": done(row(_at_log=ACCOUNT + ":" + MAILER, n=120))}))
        r = box.run(SCRIPT, "proof", *ARGS, ZUUBA_READER_NOW=NOW)
        self.assertIn("no line at all in the window: " + SWEEPER, r.json["missing"])


class Errors(unittest.TestCase):
    def read(self, results=None, *more, **env):
        self.box = k.Box(self, rules(results))
        return self.box.run(SCRIPT, "errors", *ARGS, *more, **dict({"ZUUBA_READER_NOW": NOW}, **env))

    def test_rows_come_back_grouped_with_ids_and_times_taken_out(self):
        r = self.read(None, "--account-field", "accountId")
        self.assertEqual((r.status, r.json["ok"], r.json["unread"]), (0, True, []), r)
        rows = {(x["service"], x["signature"]): x for x in r.json["rows"]}
        charge = rows[(API, "charge <num> failed for order <id>")]
        # Two messages that differ only by an id are one row; distinct accounts cannot be added, so the larger stands.
        self.assertEqual((charge["count"], charge["merged"], charge["accounts"], charge["level"], charge["by"]), (5, 2, 2, "error", "level"))
        self.assertEqual((charge["first"], charge["last"]), ("2026-11-26T04:00:00Z", "2026-11-26T05:00:00Z"))
        mail = rows[(MAILER, "[ERROR] <time> could not send to queue <num>")]
        self.assertEqual((mail["count"], mail["by"], mail["level"]), (2, "text", "text"))
        self.assertEqual({k_ for k_ in charge}, {"service", "level", "crash", "by", "signature", "place", "own-code", "id", "count",
                                                 "accounts", "people", "first", "last", "born", "sample", "merged"})

    def test_it_filters_on_the_level_field_with_every_case_spelt_out(self):
        self.read()
        q = query(self.box, 'level in ["error"')
        for word in ('"error"', '"Error"', '"ERROR"', '"fatal"', '"WARN"'):
            self.assertIn(word, q)
        text = query(self.box, "like /error/")
        for word in ("/error/", "/Error/", "/ERROR/", "/Task timed out/", "/Status: timeout/"):
            self.assertIn(word, text)
        # The flag for "any case" once matched nothing without failing: it is never used.
        for call in self.box.calls("logs", "start-query"):
            self.assertNotIn("(?i)", self.box.option(call, "--query-string"))
        # Structured logs are never searched for the word: healthy lines hold it too.
        self.assertNotIn(API, [g for c in self.box.calls("logs", "start-query") if "like /error/" in "\n".join(c["args"])
                               for g in c["args"]])

    def test_the_window_goes_to_the_tool_as_given(self):
        self.read()
        for call in self.box.calls("logs", "start-query"):
            self.assertEqual((self.box.option(call, "--start-time"), self.box.option(call, "--end-time")),
                             ("1795665600", "1795687200"))

    def test_a_crash_is_never_dropped_for_being_rare(self):
        r = self.read(None, "--max-rows", "1")
        crashes = [x for x in r.json["rows"] if x["crash"]]
        self.assertEqual([(x["service"], x["count"]) for x in crashes], [(SWEEPER, 1)])
        self.assertEqual(len(r.json["rows"]), 1)
        self.assertTrue(any("no crash was dropped" in m for m in r.json["missing"]))

    def test_a_failed_request_with_no_error_line_is_still_a_row(self):
        r = self.read(None, "--status-field", "statusCode")
        row_ = [x for x in r.json["rows"] if x["by"] == "status"][0]
        self.assertEqual((row_["service"], row_["level"], row_["count"], row_["signature"]), (API, "502", 4, "answered 502"))

    def test_more_matches_than_one_read_returns_is_said_never_hidden(self):
        r = self.read({"q-text": done(row(ms=T1, _at_log=ACCOUNT + ":" + MAILER, _at_message="error one"), matched=25000)})
        self.assertEqual(r.status, 0)
        self.assertTrue(any(u["what"] == "errors in text, in full" and "25000" in u["why"] for u in r.json["unread"]), r.json["unread"])

    def test_a_query_that_did_not_finish_is_unread_and_the_rest_still_comes_back(self):
        r = self.read({"q-text": {"status": "Failed", "results": []}})
        self.assertEqual((r.status, r.json["ok"]), (0, True))
        self.assertEqual([u["what"] for u in r.json["unread"]], ["errors in text"])
        self.assertTrue(r.json["rows"])
        r = self.read({"q-text": {"status": "Failed", "results": []}, "q-errors": {"status": "Timeout", "results": []}})
        self.assertEqual((r.status, r.json["ok"], r.json["rows"]), (1, False, []))

    def test_a_query_the_tool_turned_down_is_never_waited_on(self):
        self.box = k.Box(self, rules(extra=[{"match": ["logs", "start-query"], "has": ["like /error/"], "code": 254,
                                             "err": "An error occurred (MalformedQueryException) when calling the StartQuery operation: unexpected symbol"}]))
        r = self.box.run(SCRIPT, "errors", *ARGS, ZUUBA_READER_NOW=NOW)
        self.assertEqual(r.status, 0, r)
        self.assertIn("MalformedQueryException", r.json["unread"][0]["why"])
        self.assertEqual(len(self.box.calls("logs", "get-query-results")), 1)

    def test_a_query_still_running_at_the_limit_is_stopped_and_reported(self):
        r = self.read({"q-text": {"status": "Running", "results": []}}, "--wait-seconds", "0.2", "--poll-seconds", "0.05")
        self.assertIn("still running", [u for u in r.json["unread"] if u["what"] == "errors in text"][0]["why"])
        self.assertEqual(len(self.box.calls("logs", "stop-query")), 1)

    def test_partial_results_are_never_read_while_a_query_is_running(self):
        running = {"status": "Running", "results": [row(ms=T1, _at_log=ACCOUNT + ":" + MAILER, _at_message="error half")]}
        full = done(row(ms=T1, _at_log=ACCOUNT + ":" + MAILER, _at_message="error whole"))
        r = self.read({"q-text": {"seq": [{"out": running}, {"out": full}]}}, "--poll-seconds", "0.01")
        self.assertEqual([x["signature"] for x in r.json["rows"] if x["by"] == "text"], ["error whole"])


class LeavingOut(unittest.TestCase):
    def read(self, ids, *more):
        self.box = k.Box(self, rules())
        listed = self.box.file("leave-out.txt", "".join(i + "\n" for i in ids))
        return self.box.run(SCRIPT, "errors", *ARGS, "--leave-out", listed, *more, ZUUBA_READER_NOW=NOW)

    def test_the_accounts_given_are_left_out_by_every_field_named_and_lines_with_none_are_kept(self):
        r = self.read(["acct-1", "# a note", "", "acct-2"], "--account-field", "accountId", "--account-field", "store_id")
        self.assertEqual(r.json["left-out"], {"given": 2, "done": True, "by": ["accountId", "store_id"], "why": ""})
        for call in self.box.calls("logs", "start-query"):
            self.assertIn('| filter not ((ispresent(accountId) and accountId in ["acct-1", "acct-2"]) or '
                          '(ispresent(store_id) and store_id in ["acct-1", "acct-2"]))', self.box.option(call, "--query-string"))

    def test_an_empty_list_adds_no_filter_at_all(self):
        r = self.read([], "--account-field", "accountId")
        self.assertEqual((r.status, r.json["left-out"]["given"], r.json["left-out"]["done"]), (0, 0, False))
        self.assertEqual(r.json["left-out"]["why"], "none given")
        for call in self.box.calls("logs", "start-query"):
            q = self.box.option(call, "--query-string")
            self.assertNotIn("in []", q)
            self.assertNotIn("filter not", q)

    def test_accounts_that_could_not_be_left_out_are_said_so_and_the_read_goes_on(self):
        r = self.read(["acct-1"])
        self.assertEqual((r.status, r.json["left-out"]["done"]), (0, False))
        self.assertIn("no field", r.json["left-out"]["why"])
        self.assertTrue(r.json["rows"])
        r = self.read(['acct"1'], "--account-field", "accountId")
        self.assertEqual((r.status, r.json["left-out"]["done"]), (0, False))


class Failures(unittest.TestCase):
    def read(self, *more):
        def points(metric, fn, values):
            return {"match": ["cloudwatch", "get-metric-statistics"], "has": [metric, "Value=shop-production-" + fn],
                    "out": {"Label": metric, "Datapoints": [{"Timestamp": "2026-11-26T0%d:00:00Z" % i, "Sum": v, "Unit": "Count"}
                                                            for i, v in enumerate(values, 4)]}}
        extra = [points("Invocations", "mailer", [40.0, 41.0]), points("Errors", "mailer", [0.0, 3.0]),
                 points("Throttles", "mailer", [0.0, 0.0]),
                 {"match": ["cloudwatch", "get-metric-statistics"], "out": {"Label": "x", "Datapoints": []}}]
        self.box = k.Box(self, rules(extra=extra))
        return self.box.run(SCRIPT, "failures", *ARGS, *more, ZUUBA_READER_NOW=NOW)

    def test_a_function_that_failed_and_one_that_never_ran_are_rows_whatever_was_logged(self):
        r = self.read()
        self.assertEqual((r.status, r.json["ok"]), (0, True), r)
        rows = {x["function"]: x for x in r.json["rows"]}
        self.assertEqual((rows["shop-production-mailer"]["runs"], rows["shop-production-mailer"]["failed"]), (81, 3))
        self.assertEqual(rows["shop-production-mailer"]["service"], MAILER)
        self.assertEqual((rows["shop-production-sweeper"]["never-ran"], rows["shop-production-sweeper"]["runs"]), (True, None))
        self.assertEqual(r.json["looked-at"]["functions"], 2)
        self.assertFalse(r.json["left-out"]["done"])
        self.assertEqual(r.json["complete-through"], "2026-11-26T09:55:00Z")
        calls = self.box.calls("cloudwatch", "get-metric-statistics")
        self.assertEqual(len(calls), 6)
        for call in calls:
            self.assertEqual((self.box.option(call, "--statistics"), self.box.option(call, "--namespace"),
                              self.box.option(call, "--start-time"), self.box.option(call, "--period")),
                             ("Sum", "AWS/Lambda", "2026-11-26T04:00:00Z", "300"))

    def test_a_healthy_function_is_counted_and_not_listed(self):
        r = self.read()
        self.assertEqual(r.json["looked-at"]["healthy"], 0)
        self.assertEqual(len(r.json["rows"]), 2)


class History(unittest.TestCase):
    def test_fourteen_days_each_with_its_count_and_the_last_full_day_named(self):
        box = k.Box(self, rules())
        r = box.run(SCRIPT, "history", "--region", "eu-west-1", "--groups", "/aws/lambda/shop-production-", "--end", "2026-11-26T10:00:00Z",
                    "--service", MAILER, "--signature", "[ERROR] <time> could not send to queue <num>", ZUUBA_READER_NOW=NOW)
        self.assertEqual((r.status, r.json["ok"]), (0, True), r)
        self.assertEqual(len(r.json["rows"]), 14)
        self.assertEqual(r.json["rows"][0], {"day": "2026-11-13", "count": 0})
        self.assertEqual(r.json["rows"][-2:], [{"day": "2026-11-25", "count": 6}, {"day": "2026-11-26", "count": 2}])
        self.assertEqual(r.json["complete-through"], "2026-11-25")
        self.assertIn('@message like "could not send to queue"', query(box, "formatDate"))
        call = box.calls("logs", "start-query")[0]
        self.assertEqual(int(box.option(call, "--end-time")) - int(box.option(call, "--start-time")), 14 * 86400)

    def test_a_signature_with_nothing_fixed_to_search_for_is_refused(self):
        box = k.Box(self, rules())
        r = box.run(SCRIPT, "history", "--region", "eu-west-1", "--groups", "/aws/lambda/shop-production-", "--end", "2026-11-26T10:00:00Z",
                    "--service", MAILER, "--signature", "<num> at <time>")
        self.assertEqual((r.status, r.json["fault"]), (2, "bad-arguments"), r)


if __name__ == "__main__":
    unittest.main()
