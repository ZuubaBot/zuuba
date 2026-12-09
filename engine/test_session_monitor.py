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
            ask={"kind": "question_dialog", "call_id": "q-1", "questions": [{"question": "Ship to prod?", "options": ["Ship", "Hold"]}]},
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
        self.assertIn("**Question - Live deploy**\n\nShip to prod?\n- Ship\n- Hold\n\n**Controls**\n", self.chat.sent[0]["text"])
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

    def test_permission_block_uses_the_waiting_session_title(self):
        driver = FakeDriver(ask={"kind": "permission_prompt", "tool": "Export"})
        self.drivers["tool"] = driver
        row = {"name": "Weekly sales", "session_id": "s1", "state": "waiting"}
        self.obs = ([("tool", driver, "desktop", row)], [])
        self.assertEqual(self.run_check(0)["sent"], 1)
        self.assertTrue(self.chat.sent[0]["text"].startswith("**Blocked - Weekly sales**\n\n"))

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
        self.assertTrue(self.chat.sent[0]["text"].startswith("**Failed - Release run**"))
        self.assertIn("Smoke test returned 500", self.chat.sent[0]["text"])

        # Subsequent passes do not repeat.
        self.assertEqual(self.run_check(15)["sent"], 0)

    def test_important_updates_skip_inactivity_and_deliver_every_finished_chat(self):
        self.ctx.profile["reach"]["digests"] = {"progress": []}
        drv = FakeDriver(final=("same-turn", "Work complete"))
        self.drivers["tool"] = drv
        rows = [{"name": str(i), "session_id": str(i), "state": "working"} for i in range(21)]
        self.obs = ([("tool", drv, "desktop", row) for row in rows], [])
        self.run_check(0)
        self.assertEqual(self.run_check(90)["sent"], 0)
        self.obs = ([("tool", drv, "desktop", dict(row, state="idle")) for row in rows], [])
        self.assertEqual(self.run_check(91)["sent"], 20)
        self.assertEqual(self.run_check(92)["sent"], 1)
        self.assertEqual(self.run_check(93)["sent"], 0)
        self.assertEqual(len({m["text"] for m in self.chat.sent}), 21)

    def test_missing_chat_waits_for_a_confirmed_terminal_outcome_in_important_mode(self):
        self.ctx.profile["reach"]["digests"] = {"progress": []}
        drv = FakeDriver(turn_status={"status": "working", "summary": "Still running"})
        self.drivers["tool"] = drv
        row = {"name": "Build", "session_id": "build", "state": "working"}
        self.obs = ([("tool", drv, "desktop", row)], [])
        self.run_check(0)
        self.obs = ([], [])
        self.run_check(5)
        self.assertEqual(self.run_check(10)["sent"], 0)
        drv._turn_status = {"status": "failed", "summary": "Build failed", "key": "turn-1"}
        self.assertEqual(self.run_check(15)["sent"], 1)
        self.assertIn("Build failed", self.chat.sent[0]["text"])
        self.assertEqual(self.run_check(20)["sent"], 0)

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
        self.assertTrue(self.chat.sent[-1]["text"].startswith("**Finished - Long build**"))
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

    def test_desktop_quota_prose_never_records_cooldown_and_worker_uses_static_reason(self):
        drv = FakeDriver(final=("f-q", "We hit a rate limit while discussing 429 retries"), quota=True)
        self.drivers["tool"] = drv
        desk_row = {"name": "Design chat", "session_id": "s-desk", "state": "working", "kind": "interactive"}
        work_row = {"name": "demo-w-7-fix", "session_id": "s-wrk", "state": "working", "kind": "bg"}
        self.obs = ([("tool", drv, "desktop", desk_row), ("tool", drv, "sessions", work_row)], [])
        self.run_check(0)
        self.obs = ([("tool", drv, "desktop", dict(desk_row, state="idle")),
                     ("tool", drv, "sessions", dict(work_row, state="idle"))], [])
        with patch.object(session_monitor.providers, "record_cooldown") as rec_cd:
            self.run_check(5)
        self.assertEqual(rec_cd.call_count, 1)
        # Static reason only — zero transcript prose passed to shared provider cooldown state.
        self.assertEqual(rec_cd.call_args.args, (self.ctx, "tool", "worker reached its usage limit"))

    def test_worker_catchup_does_not_repeat_after_24h_prune_or_long_backup_gap(self):
        drv = FakeDriver(final=("f-1", "Worker done"))
        self.drivers["tool"] = drv
        # Pass 1 initializes monitor at T0.
        self.run_check(0)
        # Worker spawned at T+5m finishes before T+10m -> caught up once.
        reg = {"demo-w-1-fast": {"driver": "tool", "session_id": "sw-1",
                                 "spawned_at": (self.now + dt.timedelta(minutes=5)).isoformat()}}
        when1 = self.now + dt.timedelta(minutes=10)
        with patch.object(session_monitor, "now_utc", return_value=when1), \
             patch.object(session_monitor.timing, "now_utc", return_value=when1), \
             patch.object(session_monitor.session_inventory, "observations", return_value=([], [])), \
             patch.object(session_monitor.workers, "load_registry", return_value=reg):
            r1 = session_monitor.check(self.ctx, "42")
        self.assertEqual(r1["sent"], 1)
        # 25 hours later, sw-1 is pruned from tracked, and must NOT re-alert via catch-up.
        when2 = self.now + dt.timedelta(hours=25)
        with patch.object(session_monitor, "now_utc", return_value=when2), \
             patch.object(session_monitor.timing, "now_utc", return_value=when2), \
             patch.object(session_monitor.session_inventory, "observations", return_value=([], [])), \
             patch.object(session_monitor.workers, "load_registry", return_value=reg):
            r2 = session_monitor.check(self.ctx, "42")
        self.assertEqual(r2["sent"], 0)
        # Worker spawned while backup was inactive (during the 25h gap, 30 min before when2) must NOT flood.
        reg["demo-w-2-old"] = {"driver": "tool", "session_id": "sw-2",
                               "spawned_at": (when2 - dt.timedelta(minutes=30)).isoformat()}
        when3 = when2 + dt.timedelta(minutes=5)
        with patch.object(session_monitor, "now_utc", return_value=when3), \
             patch.object(session_monitor.timing, "now_utc", return_value=when3), \
             patch.object(session_monitor.session_inventory, "observations", return_value=([], [])), \
             patch.object(session_monitor.workers, "load_registry", return_value=reg):
            r3 = session_monitor.check(self.ctx, "42")
        self.assertEqual(r3["sent"], 0)

    def test_missing_working_or_waiting_session_uses_grace_and_reports_stopped(self):
        drv = FakeDriver(
            ask={"kind": "question_dialog", "call_id": "q-1", "questions": [{"question": "Continue?"}]},
            turn_status={"status": "waiting", "summary": "Asked: Continue?", "key": "q-1"},
        )
        self.drivers["tool"] = drv
        row = {"name": "Live chat", "session_id": "s-miss", "state": "working", "kind": "interactive"}
        self.obs = ([("tool", drv, "desktop", row)], [])
        self.assertEqual(self.run_check(0)["sent"], 0)
        # First disappearance with turn_status still waiting -> grace pass, no alert yet.
        self.obs = ([], [])
        self.assertEqual(self.run_check(1)["sent"], 0)
        # Second disappearance -> reports stopped (never finished).
        self.assertEqual(self.run_check(2)["sent"], 1)
        self.assertTrue(self.chat.sent[-1]["text"].startswith("**Stopped - Live chat**"))
        self.assertNotIn("finished", self.chat.sent[-1]["text"])

    def test_quiet_hours_stall_dedupes_and_drops_when_progress_resumes_and_replaces_stale_ask(self):
        self.now = dt.datetime(2026, 12, 9, 7, 30, 0, tzinfo=dt.timezone.utc)  # 23:30 PT (quiet hours)
        drv = FakeDriver(
            progress={"summary": "Step 1", "updated_at": "2026-12-09T07:25:00+00:00"},
            ask={"kind": "question_dialog", "call_id": "q-old", "questions": [{"question": "Old Q?"}]},
        )
        self.drivers["tool"] = drv
        wrow = {"name": "Quiet build", "session_id": "s-qb", "state": "working", "kind": "interactive"}
        qrow = {"name": "Quiet ask", "session_id": "s-qa", "state": "waiting", "kind": "interactive"}
        self.obs = ([("tool", drv, "desktop", wrow), ("tool", drv, "desktop", qrow)], [])
        self.run_check(0)
        # 50 min and 110 min into quiet hours: stall queues ONCE (updated in place), ask queues ONCE.
        r1 = self.run_check(50)
        self.assertEqual((r1["sent"], r1["deferred"]), (0, 2))
        r2 = self.run_check(110)
        self.assertEqual((r2["sent"], r2["deferred"]), (0, 2))
        # Before morning: build resumes progress (clears stall) and ask changes to q-new (drops q-old).
        drv._progress = {"summary": "Step 2", "updated_at": "2026-12-09T15:25:00+00:00"}
        drv._ask = {"kind": "question_dialog", "call_id": "q-new", "questions": [{"question": "New Q?"}]}
        r3 = self.run_check(8 * 60)  # 07:30 PT (morning)
        self.assertEqual((r3["sent"], r3["deferred"]), (1, 0))
        self.assertEqual(len(self.chat.sent), 1)
        self.assertIn("New Q?", self.chat.sent[0]["text"])
        self.assertNotIn("Old Q?", self.chat.sent[0]["text"])
        self.assertNotIn("no visible progress", self.chat.sent[0]["text"])

    def test_send_loop_breaks_on_first_failure_preserving_order(self):
        attempts = []
        orig_send = self.chat.send

        def counting_send(text, owner, chat_dir):
            attempts.append(text)
            return orig_send(text, owner, chat_dir)

        self.chat.send = counting_send
        self.chat.fail = True
        drv1 = FakeDriver(ask={"kind": "question_dialog", "call_id": "a1", "questions": [{"question": "Q1?"}]})
        drv2 = FakeDriver(ask={"kind": "question_dialog", "call_id": "a2", "questions": [{"question": "Q2?"}]})
        self.drivers["t1"] = drv1
        self.drivers["t2"] = drv2
        self.obs = ([
            ("t1", drv1, "desktop", {"name": "One", "session_id": "s1", "state": "waiting", "kind": "interactive"}),
            ("t2", drv2, "desktop", {"name": "Two", "session_id": "s2", "state": "waiting", "kind": "interactive"}),
        ], [])
        r1 = self.run_check(0)
        self.assertEqual((r1["sent"], r1["deferred"]), (0, 2))
        self.assertEqual(len(attempts), 1)  # Stopped after first failure instead of timing out twice.
        self.chat.fail = False
        r2 = self.run_check(5)
        self.assertEqual((r2["sent"], r2["deferred"]), (2, 0))
        self.assertIn("Q1?", self.chat.sent[0]["text"])
        self.assertIn("Q2?", self.chat.sent[1]["text"])

    def test_monitor_sessions_enforces_local_pairing_and_active_statuses(self):
        import failover
        self.assertNotIn("waiting for backup turn to stop", failover.ACTIVE_INBOX_STATUSES)
        self.assertNotIn("lease moved", failover.ACTIVE_INBOX_STATUSES)
        self.assertNotIn("waiting for native reader to stop", failover.ACTIVE_INBOX_STATUSES)
        chat = SimpleNamespace(inbox_owner=lambda _d: None)
        ctx = SimpleNamespace(chat=chat, chat_dir=self.home)
        with patch.object(failover.session_monitor, "check") as chk:
            self.assertIsNone(failover.monitor_sessions(ctx, "42"))
            chat.inbox_owner = lambda _d: "99"
            self.assertIsNone(failover.monitor_sessions(ctx, "42"))
            chk.assert_not_called()
            chat.inbox_owner = lambda _d: "42"
            failover.monitor_sessions(ctx, "42")
            chk.assert_called_once_with(ctx, "42")

    def test_cmd_pending_reopened_ended_bg_session_is_visible_on_desktop(self):
        import workers
        repo = os.path.realpath(self.home)
        drv = FakeDriver(ask={"kind": "question_dialog", "call_id": "re-1", "questions": [{"question": "Reopened?"}]})
        drv.sessions = lambda: [{"name": "demo-w-9-old", "session_id": "s-re", "state": "ended",
                                 "kind": "bg", "pid": None, "cwd": repo, "waiting_for": None, "driver": "ext"}]
        drv.external_sessions = lambda trees: [{"name": "Reopened chat", "session_id": "s-re", "state": "waiting",
                                                "waiting_for": "question", "cwd": repo, "kind": "interactive"}]
        ctx = SimpleNamespace(
            checkout=repo, manager="zuuba-demo", relay_prefix="zuuba-demo-relay-",
            profile={"ai_tool": {"driver": "ext"}},
            worker_re=SimpleNamespace(match=lambda name: name.startswith("demo-w-")),
            ours=lambda name: False, path=lambda *parts: os.path.join(self.home, *parts),
            all_sessions=drv.sessions, ai_drivers=lambda: [("ext", drv)],
            driver=lambda name: drv, answer=lambda d: d,
        )
        captured = []
        with patch.object(workers.capacity, "linked_worktrees", return_value=[repo]), \
             patch.object(workers, "out", side_effect=captured.append):
            workers.cmd_pending(ctx, SimpleNamespace(new=False, peek=True, ack=None))
        self.assertEqual([w["name"] for w in captured[-1]["waiting"]], ["Reopened chat"])

    def test_quiet_hours_delivers_immediately_when_owner_was_recently_active(self):
        import json
        # 07:30 UTC = 23:30 PT (inside 23:00-07:00 quiet hours)
        self.now = dt.datetime(2026, 12, 9, 7, 30, 0, tzinfo=dt.timezone.utc)
        with open(os.path.join(self.home, "owner-activity.json"), "w", encoding="utf-8") as fh:
            json.dump({"last_owner_activity_at": "2026-12-09T07:15:00+00:00"}, fh)
        drv = FakeDriver(ask={"kind": "question_dialog", "call_id": "q-awake", "questions": [{"question": "Release now?"}]})
        self.drivers["tool"] = drv
        self.obs = ([("tool", drv, "desktop", {"name": "Night deploy", "session_id": "s-awake", "state": "waiting"})], [])
        r = self.run_check(0)
        self.assertEqual((r["sent"], r["deferred"]), (1, 0))
        self.assertIn("Release now?", self.chat.sent[0]["text"])

    def test_peer_machine_worker_start_wait_and_finish_alerts_and_offline_guard(self):
        peers = [{"machine": "peer-b", "age_s": 10, "sessions": [], "unavailable": []}]
        with patch.object(session_monitor.session_inventory, "peer_snapshots", return_value=(peers, False)):
            self.assertEqual(self.run_check(0)["sent"], 0)
        # Worker spawns on peer-b -> Started alert.
        peers = [{"machine": "peer-b", "age_s": 5, "sessions": [
            {"name": "demo-w-4689-release", "provider": "antigravity", "source": "sessions", "state": "working"},
        ], "unavailable": []}]
        with patch.object(session_monitor.session_inventory, "peer_snapshots", return_value=(peers, False)):
            r1 = self.run_check(5)
        self.assertEqual(r1["sent"], 1)
        self.assertTrue(self.chat.sent[-1]["text"].startswith("**Started - demo-w-4689-release**"))
        self.assertIn("Working on peer-b.", self.chat.sent[-1]["text"])
        # Peer goes offline -> must NOT emit false Finished alert.
        with patch.object(session_monitor.session_inventory, "peer_snapshots", return_value=([], False)):
            self.assertEqual(self.run_check(10)["sent"], 0)
        # Peer checks back in without the worker -> Finished alert.
        peers = [{"machine": "peer-b", "age_s": 5, "sessions": [], "unavailable": []}]
        with patch.object(session_monitor.session_inventory, "peer_snapshots", return_value=(peers, False)):
            r2 = self.run_check(15)
        self.assertEqual(r2["sent"], 1)
        self.assertTrue(self.chat.sent[-1]["text"].startswith("**Finished - demo-w-4689-release**"))
        self.assertIn("Finished on peer-b.", self.chat.sent[-1]["text"])

    def test_escalated_question_suppresses_duplicate_monitor_alert_without_hiding_blocks_or_later_questions(self):
        import json
        esc_path = os.path.join(self.home, "escalations.json")
        created = self.now.isoformat()
        expires = (self.now + dt.timedelta(hours=1)).isoformat()
        with open(esc_path, "w", encoding="utf-8") as fh:
            json.dump({"items": {
                "q2aa": {"id": "q2aa", "provider": "tool", "session_id": "s-esc", "title": "Escalated chat",
                         "status": "open", "created_at": created, "expires_at": expires},
                "q3bb": {"id": "q3bb", "provider": "tool", "session_id": "s-perm", "title": "Perm chat",
                         "status": "open", "created_at": created, "expires_at": expires},
                "q4cc": {"id": "q4cc", "provider": "tool", "session_id": "s-ans", "title": "Answered earlier",
                         "status": "answered", "created_at": created, "expires_at": expires},
            }}, fh)
        q_drv = FakeDriver(ask={"kind": "question_dialog", "call_id": "q-1", "questions": [{"question": "Pick one?"}]})
        p_drv = FakeDriver(ask={"kind": "permission_prompt", "tool": "Shell"})
        self.drivers["tool"] = q_drv
        self.obs = ([
            ("tool", q_drv, "desktop", {"name": "Escalated chat", "session_id": "s-esc", "state": "waiting"}),
            ("tool", p_drv, "desktop", {"name": "Perm chat", "session_id": "s-perm", "state": "waiting"}),
            ("tool", q_drv, "desktop", {"name": "Answered earlier", "session_id": "s-ans", "state": "waiting"}),
        ], [])
        peers = [{"machine": "peer-b", "age_s": 5, "sessions": [
            {"name": "Remote Q", "provider": "tool", "source": "desktop", "state": "waiting"},
        ], "open_escalations": [
            {"id": "q9zz", "provider": "tool", "title": "Remote Q", "created_at": created},
        ], "unavailable": []}]
        with patch.object(session_monitor.session_inventory, "peer_snapshots", return_value=(peers, False)), \
             patch.object(session_monitor.delegate, "now_utc", return_value=self.now):
            r = self.run_check(0)
        # s-esc and peer Remote Q are suppressed; s-perm (Blocked) and s-ans (previous escalation already answered) alert.
        self.assertEqual(r["sent"], 2)
        texts = [m["text"] for m in self.chat.sent]
        self.assertTrue(any(t.startswith("**Blocked - Perm chat**") for t in texts), texts)
        self.assertTrue(any(t.startswith("**Question - Answered earlier**") for t in texts), texts)
        self.assertFalse(any("Escalated chat" in t for t in texts), texts)
        self.assertFalse(any("Remote Q" in t for t in texts), texts)


if __name__ == "__main__":
    unittest.main()
