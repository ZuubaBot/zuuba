"""readerkit: the rules every reader keeps, whatever its tool.

  python3 -m unittest discover -s packs/monitoring -p 'test_*.py'
"""

import io
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import readerkit as kit  # noqa: E402
import testkit_readers as k  # noqa: E402


class Signature(unittest.TestCase):
    def test_times_ids_and_long_numbers_go_and_short_numbers_stay(self):
        for message, wanted in (
                ("2026-11-26T04:00:01.123Z upstream answered 502 after 3 tries", "<time> upstream answered 502 after 3 tries"),
                ("order 9f8b6c1e-1111-4222-8333-4444aaaa6666 not found", "order <id> not found"),
                ("charge 4411223344 failed at 0x7ffee4 for 9a8b7c6d5e4f3a2b1c0d", "charge <num> failed at <hex> for <id>"),
                ("  spread\n over   lines ", "spread over lines"),
                ("deadbeefdeadbeefdead is a word of letters only? no, it has no digit", "deadbeefdeadbeefdead is a word of letters only? no, it has no digit"),
                (None, "")):
            self.assertEqual(kit.signature(message), wanted)
        self.assertEqual(len(kit.signature("x" * 500)), 200)

    def test_two_lines_of_one_fault_get_one_signature(self):
        self.assertEqual(kit.signature("job 1234567 for account 55512 stalled at 2026-11-26 04:00:01"),
                         kit.signature("job 7654321 for account 99812 stalled at 2026-11-27 16:20:59"))


class Window(unittest.TestCase):
    def test_an_instant_needs_a_value_and_an_offset(self):
        self.assertEqual(kit.iso(kit.instant("2026-11-26T06:00:00+02:00", "start")), "2026-11-26T04:00:00Z")
        self.assertEqual(kit.iso(kit.instant("2026-11-26T04:00:00Z", "start")), "2026-11-26T04:00:00Z")
        for bad in ("", "   ", None, "yesterday", "2026-11-26T04:00:00", "2026-11-26"):
            with self.assertRaises(kit.Stop) as stop:
                kit.instant(bad, "start")
            self.assertEqual((stop.exception.fault, stop.exception.status), ("no-window", 2), bad)

    def test_a_window_runs_forwards_and_a_day_is_a_day(self):
        with self.assertRaises(kit.Stop):
            kit.window("2026-11-26T04:00:00Z", "2026-11-26T04:00:00Z")
        self.assertEqual(kit.day("2026-11-26", "first").isoformat(), "2026-11-26")
        for bad in ("", None, "26/11/2026", "2026-11-26T04:00:00Z"):
            with self.assertRaises(kit.Stop):
                kit.day(bad, "first")


class Machine(unittest.TestCase):
    def setUp(self):
        self.dir = k.tmp(self)
        del kit._SECRETS[:]
        patch = mock.patch.dict(os.environ, {}, clear=False)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("ZUUBA_TEST_TOKEN", None)

    def access(self, text, mode=0o600):
        path = os.path.join(self.dir, "readers.json")
        with open(path, "w") as fh:
            fh.write(text)
        os.chmod(path, mode)
        return path

    def test_a_value_comes_from_the_environment_first_then_the_access_file(self):
        path = self.access(json.dumps({"ZUUBA_TEST_TOKEN": "from-the-file", "OTHER": "x"}))
        self.assertEqual(kit.setting("ZUUBA_TEST_TOKEN", path), "from-the-file")
        os.environ["ZUUBA_TEST_TOKEN"] = "from-the-environment"
        self.assertEqual(kit.setting("ZUUBA_TEST_TOKEN", path), "from-the-environment")

    def test_a_missing_value_names_itself_and_never_guesses(self):
        for path in (None, os.path.join(self.dir, "no-such-file"), self.access("{}")):
            with self.assertRaises(kit.Stop) as stop:
                kit.setting("ZUUBA_TEST_TOKEN", path, fix="make one")
            self.assertEqual((stop.exception.fault, stop.exception.fix), ("no-access", "make one"))
            self.assertIn("ZUUBA_TEST_TOKEN", stop.exception.error)
        self.assertEqual(kit.setting("ZUUBA_TEST_TOKEN", None, needed=False), "")

    def test_an_access_file_others_can_read_or_that_is_not_json_is_refused(self):
        for path in (self.access(json.dumps({"ZUUBA_TEST_TOKEN": "t0p"}), mode=0o640), self.access("ZUUBA_TEST_TOKEN=t0p")):
            with self.assertRaises(kit.Stop) as stop:
                kit.setting("ZUUBA_TEST_TOKEN", path)
            self.assertEqual(stop.exception.fault, "no-access")
            self.assertNotIn("t0p", stop.exception.error + stop.exception.fix)

    def test_a_secret_once_read_can_never_be_printed(self):
        path = self.access(json.dumps({"ZUUBA_TEST_TOKEN": "t0p-s3cret-value"}))
        kit.setting("ZUUBA_TEST_TOKEN", path)
        printed = io.StringIO()
        with mock.patch.object(sys, "stdout", printed), self.assertRaises(SystemExit):
            kit.out(kit.answer("read-x", "errors", rows=[{"sample": "the tool said: bad token t0p-s3cret-value"}]))
        self.assertNotIn("t0p-s3cret-value", printed.getvalue())
        self.assertIn("<secret>", printed.getvalue())
        # What is not a secret is not struck out.
        kit.setting("ZUUBA_TEST_TOKEN", path, secret=False)
        self.assertEqual(kit.scrub("profile reader-only"), "profile reader-only")

    def test_the_list_of_accounts_may_be_empty_and_must_be_readable(self):
        path = os.path.join(self.dir, "out.txt")
        with open(path, "w") as fh:
            fh.write("# the team's own\nacct-1\n\n  acct-2  \n")
        self.assertEqual(kit.leave_out(path), ["acct-1", "acct-2"])
        self.assertEqual(kit.leave_out(""), [])
        open(path, "w").close()
        self.assertEqual(kit.leave_out(path), [])
        with self.assertRaises(kit.Stop):
            kit.leave_out(os.path.join(self.dir, "no-such-file"))


class Form(unittest.TestCase):
    def test_every_answer_has_every_key(self):
        doc = kit.answer("read-x", "errors", rows=[1])
        self.assertEqual(list(doc), ["reader", "read", "ok", "looked-at", "missing", "asked", "covered", "complete-through",
                                     "left-out", "unread", "cannot-tell", "cost", "rows"])
        self.assertEqual((doc["ok"], doc["rows"], doc["left-out"]["done"]), (True, [1], False))

    def test_a_limit_on_rows_is_applied_after_what_must_be_kept(self):
        rows = [{"n": 1, "count": 900}, {"n": 2, "count": 1, "crash": True}, {"n": 3, "count": 50}, {"n": 4, "count": 2, "crash": True}]
        kept, dropped = kit.keep_rows(rows, 3, lambda r: r.get("crash"))
        self.assertEqual(([r["n"] for r in kept], dropped), ([2, 4, 1], 1))
        kept, dropped = kit.keep_rows(rows, 1, lambda r: r.get("crash"))
        self.assertEqual(([r["n"] for r in kept], dropped), ([2, 4], 2))

    def test_a_fault_in_the_reader_itself_is_still_said_in_the_one_form(self):
        printed = io.StringIO()

        def broken():
            raise KeyError("oops")
        with mock.patch.object(sys, "stdout", printed), mock.patch.object(sys, "argv", ["x.py", "errors"]), self.assertRaises(SystemExit) as stop:
            kit.run("read-x", broken)
        doc = json.loads(printed.getvalue())
        self.assertEqual((stop.exception.code, doc["ok"], doc["fault"], doc["read"]), (1, False, "reader-broke", "errors"))


if __name__ == "__main__":
    unittest.main()
