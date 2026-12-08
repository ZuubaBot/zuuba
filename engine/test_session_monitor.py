"""Proactive host-watcher session monitoring while backup chat is active."""

import datetime as dt
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import session_monitor


class FakeChat:
    def __init__(self):
        self.sent = []
        self.fail = False

    def send(self, text, owner, chat_dir):
        if self.fail:
            return {"ok": False, "sent": [], "plain": 0, "error": "down"}
        self.sent.append({"text": text, "owner": owner})
        return {"ok": True, "sent": [len(self.sent)], "plain": 0, "error": None}


class FakeDriver:
    def __init__(self, *, ask=None, progress=None, actions=None, final=(None, None), turn_status=None, quota=False):
        self._ask = ask
        self._progress = progress or {"summary": None}
        self._actions = actions or []
        self._final = final
        self._turn_status = turn_status or {"status": "completed", "summary": None, "key": None}
        self._quota = quota

    def asking(self, sid):
        return self._ask

    def desktop_progress(self, row):
        return dict(self._progress)

    def desktop_actions(self, row):
        return list(self._actions)

    def desktop_turn_status(self, row):
        return dict(self._turn_status)

    def final_message(self, sid):
        return self._final

    def is_quota_error(self, text):
        return bool(self._quota and text)


class SessionMonitorTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = self._tmp.name
        self.chat = FakeChat()
        self.drivers = {}
        self.obs = ([], [])
        self.now = dt.datetime(2026, 12, 8, 18, 0, 0, tzinfo=dt.timezone.utc)  # 10:00 AM PT (outside quiet hours)
        self.ctx = SimpleNamespace(
            home=self.home,
            chat=self.chat,
            chat_dir=self.home,
            profile={
                "ai_tool": {"driver": "primary"},
                "reach": {
                    "timezone": "America/Los_Angeles",
                    "quiet_hours": {"from": "23:00", "to": "07:00"},
                },
            },
            worker_re=SimpleNamespace(match=lambda name: name.startswith("demo-w-")),
            path=lambda *parts: os.path.join(self.home, *parts),
            driver=lambda name: self.drivers[name],
        )

    def run_check(self, minutes=0):
        when = self.now + dt.timedelta(minutes=minutes)
        with patch.object(session_monitor, "now_utc", return_value=when), \
             patch.object(session_monitor.timing, "now_utc", return_value=when), \
             patch.object(session_monitor.session_inventory, "observations", return_value=self.obs), \
             patch.object(session_monitor.workers, "load_registry", return_value={}):
            return session_monitor.check(self.ctx, "42")

    def test_idle_baseline_is_silent_and_waiting_alerts_once(self):
        drv = FakeDriver(
            ask={"kind": "question_dialog", "call_id": "q-1", "questions": [{"question": "Ship to prod?"}]},
            actions=["send"],
            final=("m-old", "Old finished summary"),
        )
        self.drivers["tool"] = drv
        idle_row = {"name": "Old chat", "session_id": "s-idle", "state": "idle", "kind": "interactive"}
        wait_row = {"name": "Live deploy", "session_id": "s-wait", "state": "waiting", "kind": "interactive"}
        self.obs = ([("tool", drv, "desktop", idle_row), ("tool", drv, "desktop", wait_row)], [])

        r1 = self.run_check(0)
        self.assertEqual(r1["sent"], 1)
        self.assertEqual(len(self.chat.sent), 1)
        self.assertIn("Live deploy", self.chat.sent[0]["text"])
        self.assertIn("Ship to prod?", self.chat.sent[0]["text"])
        self.assertIn("session send Live deploy", self.chat.sent[0]["text"])

        # Repeating the same waiting question does not duplicate.
        r2 = self.run_check(5)
        self.assertEqual(r2["sent"], 0)
        self.assertEqual(len(self.chat.sent), 1)

        # A new question call_id triggers a fresh alert.
        drv._ask = {"kind": "question_dialog", "call_id": "q-2", "questions": [{"question": "Rollback?"}]}
        r3 = self.run_check(10)
        self.assertEqual(r3["sent"], 1)
        self.assertIn("Rollback?", self.chat.sent[-1]["text"])

    def test_working_to_gone_and_unavailable_guard(self):
        drv = FakeDriver(
            progress={"summary": "Running migration checks", "updated_at": "2026-12-08T17:58:00+00:00"},
            turn_status={"status": "failed", "summary": "Smoke test returned 500", "key": "turn-9"},
        )
        self.drivers["tool"] = drv
        work_row = {"name": "Release run", "session_id": "s-run", "state": "working", "kind": "interactive"}
        self.obs = ([("tool", drv, "desktop", work_row)], [])
        self.assertEqual(self.run_check(0)["sent"], 0)

        # Temporarily unavailable desktop source must NOT falsely report completion.
        self.obs = ([], [{"provider": "tool", "source": "desktop"}])
        self.assertEqual(self.run_check(5)["sent"], 0)
        self.assertEqual(self.chat.sent, [])

        # Once source is readable and the turn is gone, report the terminal failure outcome.
        self.obs = ([], [])
        self.assertEqual(self.run_check(10)["sent"], 1)
        self.assertIn("Release run", self.chat.sent[0]["text"])
        self.assertIn("failed", self.chat.sent[0]["text"])
        self.assertIn("Smoke test returned 500", self.chat.sent[0]["text"])

        # Subsequent passes do not repeat.
        self.assertEqual(self.run_check(15)["sent"], 0)

    def test_stall_detection_and_progress_reset(self):
        drv = FakeDriver(
            progress={"summary": "Waiting on build", "updated_at": "2026-12-08T17:55:00+00:00"},
            actions=["stop"],
        )
        self.drivers["tool"] = drv
        work_row = {"name": "Long build", "session_id": "s-stall", "state": "working", "kind": "interactive"}
        self.obs = ([("tool", drv, "desktop", work_row)], [])

        self.assertEqual(self.run_check(0)["sent"], 0)
        self.assertEqual(self.run_check(30)["sent"], 0)
        # 50 min since last progress (17:55 -> 18:45): stall alert fires once.
        self.assertEqual(self.run_check(45)["sent"], 1)
        self.assertIn("no visible progress", self.chat.sent[-1]["text"])
        self.assertIn("session stop Long build", self.chat.sent[-1]["text"])
        # No repeat within 60 min.
        self.assertEqual(self.run_check(60)["sent"], 0)
        # Progress advances and then finishes -> completion alert fires.
        drv._progress = {"summary": "Deploy verified", "updated_at": "2026-12-08T19:05:00+00:00"}
        self.assertEqual(self.run_check(65)["sent"], 0)
        drv._final = ("k-done", "All services healthy")
        self.obs = ([("tool", drv, "desktop", dict(work_row, state="idle"))], [])
        self.assertEqual(self.run_check(70)["sent"], 1)
        self.assertIn("finished", self.chat.sent[-1]["text"])
        self.assertIn("All services healthy", self.chat.sent[-1]["text"])

    def test_quiet_hours_defers_and_drops_cleared_questions(self):
        # 07:30 UTC = 23:30 PT (inside 23:00-07:00 quiet hours)
        self.now = dt.datetime(2026, 12, 9, 7, 30, 0, tzinfo=dt.timezone.utc)
        drv = FakeDriver(
            ask={"kind": "question_dialog", "call_id": "q-night", "questions": [{"question": "Approve?"}]},
            final=("k-fin", "Night task done"),
        )
        self.drivers["tool"] = drv
        wait_row = {"name": "Night question", "session_id": "s-q", "state": "waiting", "kind": "interactive"}
        work_row = {"name": "Night worker", "session_id": "s-w", "state": "working", "kind": "interactive"}
        self.obs = ([("tool", drv, "desktop", wait_row), ("tool", drv, "desktop", work_row)], [])

        r1 = self.run_check(0)
        self.assertEqual((r1["sent"], r1["deferred"]), (0, 1))
        # Worker finishes during quiet hours; question gets answered and resumes cleanly before morning.
        self.obs = ([
            ("tool", drv, "desktop", dict(wait_row, state="working")),
            ("tool", drv, "desktop", dict(work_row, state="idle")),
        ], [])
        r2 = self.run_check(10)
        self.assertEqual((r2["sent"], r2["deferred"]), (0, 1))
        # Morning (15:30 UTC = 07:30 PT): Night question has fresh progress, so stale question was dropped and completion flushes.
        drv._progress = {"summary": "Continuing after answer", "updated_at": "2026-12-09T15:25:00+00:00"}
        r3 = self.run_check(8 * 60)
        self.assertEqual((r3["sent"], r3["deferred"]), (1, 0))
        self.assertEqual(len(self.chat.sent), 1)
        self.assertIn("Night worker", self.chat.sent[0]["text"])
        self.assertNotIn("Approve?", self.chat.sent[0]["text"])

    def test_delivery_failure_retries_on_next_pass(self):
        drv = FakeDriver(ask={"kind": "question_dialog", "call_id": "q-retry", "questions": [{"question": "Continue?"}]})
        self.drivers["tool"] = drv
        wait_row = {"name": "Retry chat", "session_id": "s-r", "state": "waiting", "kind": "interactive"}
        self.obs = ([("tool", drv, "desktop", wait_row)], [])
        self.chat.fail = True
        r1 = self.run_check(0)
        self.assertEqual((r1["sent"], r1["deferred"]), (0, 1))
        self.chat.fail = False
        r2 = self.run_check(5)
        self.assertEqual((r2["sent"], r2["deferred"]), (1, 0))
        self.assertEqual(len(self.chat.sent), 1)

    def test_cmd_pending_includes_waiting_and_idle_desktop_sessions(self):
        import workers
        repo = os.path.realpath(self.home)
        ext_drv = FakeDriver(
            ask={"kind": "question_dialog", "call_id": "dq-1", "questions": [{"question": "Pick option?"}]},
            final=("df-1", "Desktop task done."),
        )
        ext_drv.sessions = lambda: []
        ext_drv.external_sessions = lambda trees: [
            {"name": "Waiting desktop", "session_id": "ds-1", "state": "waiting",
             "waiting_for": "question", "cwd": repo, "kind": "interactive"},
            {"name": "Idle desktop", "session_id": "ds-2", "state": "idle",
             "cwd": repo, "kind": "interactive"},
            {"name": "Other project", "session_id": "ds-3", "state": "waiting",
             "cwd": "/tmp/elsewhere-not-project", "kind": "interactive"},
        ]
        ctx = SimpleNamespace(
            checkout=repo,
            manager="zuuba-demo",
            relay_prefix="zuuba-demo-relay-",
            profile={"ai_tool": {"driver": "ext"}},
            worker_re=SimpleNamespace(match=lambda name: name.startswith("demo-w-")),
            ours=lambda name: False,
            path=lambda *parts: os.path.join(self.home, *parts),
            all_sessions=lambda: [],
            ai_drivers=lambda: [("ext", ext_drv)],
            driver=lambda name: ext_drv,
            answer=lambda d: d,
        )
        captured = []
        args = SimpleNamespace(new=False, peek=False, ack=None)
        with patch.object(workers.capacity, "linked_worktrees", return_value=[repo]), \
             patch.object(workers, "out", side_effect=captured.append):
            workers.cmd_pending(ctx, args)
        waiting = captured[-1]["waiting"]
        by_name = {w["name"]: w for w in waiting}
        self.assertEqual(sorted(by_name), ["Idle desktop", "Waiting desktop"])
        self.assertEqual(by_name["Waiting desktop"]["ask"]["kind"], "question_dialog")
        self.assertEqual(by_name["Waiting desktop"]["source"], "desktop")
        self.assertEqual(by_name["Idle desktop"]["ask"]["kind"], "finished")
        self.assertEqual(by_name["Idle desktop"]["ask"]["text"], "Desktop task done.")
        # Second run does not repeat the already-seen idle desktop session.
        captured.clear()
        with patch.object(workers.capacity, "linked_worktrees", return_value=[repo]), \
             patch.object(workers, "out", side_effect=captured.append):
            workers.cmd_pending(ctx, args)
        self.assertEqual([w["name"] for w in captured[-1]["waiting"]], ["Waiting desktop"])


if __name__ == "__main__":
    unittest.main()
