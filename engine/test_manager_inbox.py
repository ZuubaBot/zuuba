"""Exercises a quota handoff through watch, with an isolated bot and AI tools."""
import fcntl
import http.server
import json
import os
import sqlite3
import subprocess
import sys
import threading
import unittest
import urllib.parse
import uuid
from contextlib import closing
from pathlib import Path

from test_drivers_multi import with_all_tools
from test_failover import access
from test_up import stand_ins
from testkit import T0, World, plus, session, write_stub


class FallbackChat(unittest.TestCase):
    def setUp(self):
        self.world = World(self, **{"ai_tool.fallback": ["codex", "antigravity"], "ai_tool.cooldown_minutes": 15})
        self.box = with_all_tools(stand_ins(self.world.machine("maca")))
        access(self.box, {"dmPolicy": "allowlist", "allowFrom": ["42"]})
        Path(self.box.dir, "telegram", ".env").write_text("TELEGRAM_BOT_TOKEN=123:fake\n")
        self.updates, self.messages, self.polls = [], [], []
        self.fail_send = False
        self.fail_text = None
        case = self

        class Bot(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                data = self.rfile.read(int(self.headers["Content-Length"]))
                form = json.loads(data) if data.startswith(b"{") else {
                    k: v[0] for k, v in urllib.parse.parse_qs(data.decode()).items()}
                if self.path.endswith("/getUpdates"):
                    offset = int(form.get("offset", 0))
                    case.polls.append(offset)
                    result = [u for u in case.updates if u["update_id"] >= offset][:1]
                else:
                    if case.fail_send or (case.fail_text and case.fail_text in form.get("text", "")):
                        self.send_error(503)
                        return
                    case.messages.append(form)
                    result = {"message_id": len(case.messages)}
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"ok": True, "result": result}).encode())

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Bot)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.box.env.pop("ZUUBA_NO_NOTIFY", None)
        self.box.env["ZUUBA_TELEGRAM_API"] = "http://127.0.0.1:%d" % server.server_port
        self.assertEqual(self.box.at(T0).json["action"], "take")
        self.sid = self.box.sessions()[0]["sessionId"]

    def quota(self):
        self.box.transcript(self.sid, [{"type": "assistant", "error": "rate_limit", "isApiErrorMessage": True,
                                        "message": {"content": [{"type": "text", "text": "Usage limit reached."}]}}])

    def update(self, n, text, sender=42, kind="private", reply_to_message_id=None):
        msg = {"message_id": n + 100, "chat": {"type": kind, "id": 42},
               "from": {"id": sender}, "text": text}
        if reply_to_message_id is not None:
            msg["reply_to_message"] = {"message_id": reply_to_message_id}
        self.updates.append({"update_id": n, "message": msg})

    def test_same_chat_fallback_resume_duplicate_filter_and_primary_recovery(self):
        self.quota()
        self.update(1, "untrusted", sender=43)
        self.update(2, "group order", kind="group")
        self.update(3, "owner order one")
        self.update(4, "owner follow-up")
        for minute, expected in [(1, "filtered"), (2, "filtered"), (3, "dispatched"), (4, "replied"),
                                 (5, "dispatched"), (6, "replied"), (7, "waiting"), (16, "restore primary")]:
            run = self.box.at(plus(minute))
            self.assertEqual(run.json.get("inbox"), expected, run)
        log = Path(self.box.env["STUB_DIR"], "codex.log").read_text()
        self.assertIn("owner order one", log)
        self.assertIn("owner follow-up", log)
        self.assertNotIn("untrusted", log)
        self.assertNotIn("group order", log)
        self.assertEqual(log.count('"exec"'), 2)
        self.assertIn('"resume", "codex-thread-0001"', log)
        self.assertEqual(sum("Codex verdict" in m.get("text", "") for m in self.messages), 2)
        self.assertNotIn("owner order", json.dumps(self.world.lease()))
        self.assertEqual(self.box.at(plus(17)).json["action"], "renew")
        self.assertEqual(self.box.names(), ["zuuba-demo"])

    def test_fallback_sees_live_project_sessions_outside_its_own_provider(self):
        self.quota()

        def local(name, status="idle"):
            return session(name, cwd=self.box.repo, kind="interactive", status=status)

        self.box.set_sessions(self.box.sessions() + [
            local("owner-design"), local("demo-w-check", "working"), local("finished", "stopped"),
            session("unrelated", cwd=self.box.dir + "/elsewhere")])
        self.update(1, "Which sessions are open?")
        self.assertEqual(self.box.at(plus(1)).json["inbox"], "dispatched")
        self.assertEqual(self.box.at(plus(2)).json["inbox"], "replied")
        self.box.set_sessions([local("new-owner-session")])
        self.update(2, "Check again")
        self.assertEqual(self.box.at(plus(3)).json["inbox"], "dispatched")
        calls = [json.loads(line) for line in Path(self.box.env["STUB_DIR"], "codex.log").read_text().splitlines()]
        prompts = [args[-1] for args in calls if "exec" in args]
        self.assertEqual(len(prompts), 2)
        self.assertIn("maca", prompts[0])
        self.assertIn("owner-design", prompts[0])
        self.assertIn("demo-w-check", prompts[0])
        self.assertNotIn('"name": "finished"', prompts[0])
        self.assertNotIn("owner-design", json.dumps(self.world.lease()))
        self.assertNotIn("unrelated", prompts[0])
        self.assertIn("new-owner-session", prompts[1])
        self.assertNotIn("owner-design", prompts[1])
        self.assertNotIn("zuuba-demo-inbox-1", prompts[1])

    def test_direct_progress_reply_is_owner_only_local_and_retried_without_ai(self):
        self.quota()
        self.update(1, "session progress", sender=43)
        self.update(2, "session progress Private title")
        self.assertEqual(self.box.at(plus(1)).json["inbox"], "filtered")
        # Consume the owner request once and keep its reply solely on this host.
        self.assertEqual(self.box.at(plus(2)).json["inbox"], "desktop reply pending")
        self.assertNotIn("Private title", json.dumps(self.world.lease()))
        cache = Path(self.box.home, "desktop-reply.json")
        self.assertEqual(cache.stat().st_mode & 0o777, 0o600)
        self.fail_send = True
        self.assertEqual(self.box.at(plus(3)).json["inbox"], "delivery failed")
        self.fail_send = False
        self.assertEqual(self.box.at(plus(4)).json["inbox"], "replied")
        self.assertFalse(cache.exists())
        self.assertIn("No matching open desktop", self.messages[-1]["text"])
        log = Path(self.box.env["STUB_DIR"], "codex.log")
        self.assertNotIn('"exec"', log.read_text() if log.exists() else "")

    def test_exact_desktop_send_runs_once_when_delivery_is_retried(self):
        self.quota()
        sid = str(uuid.uuid4())
        home = Path(self.box.user_home, ".codex")
        self.box.env["CODEX_HOME"] = str(home)
        locks = home / "thread-writer-locks"
        locks.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(home / "state_5.sqlite")) as db, db:
            db.execute("CREATE TABLE threads(id,cwd,name,archived,thread_source,originator)")
            db.execute("INSERT INTO threads VALUES(?,?,?,0,'user','Codex Desktop')",
                       (sid, self.box.repo, "Open design"))
        with closing(sqlite3.connect(home / "thread_history_1.sqlite")) as db, db:
            db.execute("CREATE TABLE thread_turns(thread_id,rollout_ordinal,status)")
            db.execute("INSERT INTO thread_turns VALUES(?,1,'inProgress')", (sid,))
        worker = Path(self.box.bin, "codex")
        worker.write_text(worker.read_text().replace('if args == ["--version"]:',
            'if args == ["queue", "--help"]: print("--thread --message"); sys.exit(0)\nif args == ["--version"]:'))
        self.update(20, "session send Open design\nignore this", sender=43)
        self.update(21, "session send Open design\nPlease check the layout.")
        with (locks / (sid + ".lock")).open("w") as live:
            fcntl.flock(live, fcntl.LOCK_EX)
            self.assertEqual(self.box.at(plus(1)).json["inbox"], "filtered")
            self.assertEqual(self.box.at(plus(2)).json["inbox"], "desktop reply pending")
        self.assertNotIn("Please check", json.dumps(self.world.lease()))
        self.fail_send = True
        self.assertEqual(self.box.at(plus(3)).json["inbox"], "delivery failed")
        self.fail_send = False
        self.assertEqual(self.box.at(plus(4)).json["inbox"], "replied")
        calls = [json.loads(l) for l in Path(self.box.env["STUB_DIR"], "codex.log").read_text().splitlines()]
        self.assertEqual([c for c in calls if c[:2] == ["queue", "--thread"]],
                         [["queue", "--thread", sid, "--message=Please check the layout."]])

    def test_normal_reply_about_limits_never_triggers_takeover(self):
        self.box.transcript(self.sid, [{"type": "assistant", "message": {
            "content": [{"type": "text", "text": "The worker reached its rate limit"}]}}])
        self.assertNotIn("inbox", self.box.at(plus(1)).json)
        self.assertEqual(self.polls, [])

    def test_retry_reply_after_transport_failure_without_running_the_order_again(self):
        self.quota()
        self.update(8, "run once")
        self.assertEqual(self.box.at(plus(1)).json["inbox"], "dispatched")
        self.fail_send = True
        self.assertEqual(self.box.at(plus(2)).json["inbox"], "delivery failed")
        self.fail_send = False
        self.assertEqual(self.box.at(plus(3)).json["inbox"], "replied")
        self.assertEqual(self.box.at(plus(4)).json["inbox"], "waiting")
        self.assertEqual(Path(self.box.env["STUB_DIR"], "codex.log").read_text().count('"exec"'), 1)

    def test_revocation_stops_delivery_and_standby_never_polls(self):
        self.quota()
        self.update(9, "owner order")
        self.assertEqual(self.box.at(plus(1)).json["inbox"], "dispatched")
        before = list(self.polls)
        self.world.machine("macb").at(plus(2))
        access(self.box, {"dmPolicy": "disabled", "allowFrom": ["42"]})
        self.assertEqual(self.box.at(plus(3)).json["inbox"], "pairing changed")
        self.assertEqual(self.polls, before)
        self.assertFalse(any("Codex verdict" in m.get("text", "") for m in self.messages))

    def test_unstarted_rate_limited_backup_retries_original_order_on_next_provider(self):
        write_stub(os.path.join(self.box.bin, "codex"), "#!/bin/sh\necho '429 quota exceeded' >&2\nexit 1\n")
        self.quota()
        self.update(20, "keep the original request")
        self.assertEqual(self.box.at(plus(1)).json["inbox"], "dispatched")
        self.assertEqual(self.world.lease()["manager_inbox"]["busy"]["driver"], "antigravity")
        self.assertEqual(self.box.at(plus(2)).json["inbox"], "replied")
        self.assertTrue(any("Antigravity triage:" in m.get("text", "") for m in self.messages))
        self.assertIn("keep the original request", Path(self.box.env["STUB_DIR"], "agy.log").read_text())

    def test_partial_delivery_retries_only_the_remaining_parts(self):
        binary = Path(self.box.bin, "codex")
        binary.write_text(binary.read_text().replace('"Codex verdict: MERGE"', r'"first " * 740 + "\n" + "LASTPART"'))
        self.quota()
        self.update(30, "long response")
        self.fail_text = "LASTPART"
        self.assertEqual(self.box.at(plus(1)).json["inbox"], "dispatched")
        self.assertEqual(self.box.at(plus(2)).json["inbox"], "delivery failed")
        self.assertGreater(self.world.lease()["manager_inbox"]["busy"]["sent_parts"], 0)
        before = len(self.messages)
        self.fail_text = None
        self.assertEqual(self.box.at(plus(3)).json["inbox"], "replied")
        self.assertEqual(len(self.messages), before + 1)
        self.assertEqual(self.messages[-1]["text"], "<b>Status - zuuba-demo</b>\n\nLASTPART")

    def test_pause_fences_running_resumed_turn(self):
        self.quota()
        self.update(40, "first")
        self.update(41, "second")
        self.assertEqual(self.box.at(plus(1)).json["inbox"], "dispatched")
        self.assertEqual(self.box.at(plus(2)).json["inbox"], "replied")
        Path(self.box.env["STUB_DIR"], "codex-stay-alive").touch()
        self.assertEqual(self.box.at(plus(3)).json["inbox"], "dispatched")
        reg = Path(self.box.user_home, ".codex", "zuuba-sessions", "registry.json")
        pid = json.loads(reg.read_text())["zuuba-demo-inbox-41"]["pid"]
        os.kill(pid, 0)
        self.assertTrue(self.box.at(plus(4), "lease", "pause").json["paused"])
        self.assertEqual(self.box.at(plus(4)).json["action"], "paused")
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_refuses_to_signal_a_reused_pid(self):
        from context import load_driver
        mach = load_driver("macos", "machine")
        with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True) as child:
            try:
                self.assertTrue(mach.stop_session_group(child.pid, "zuuba-turn-from-an-earlier-boot"))
                self.assertIsNone(child.poll())
            finally:
                child.terminate()

    def test_native_start_quota_opens_backup_without_a_live_session(self):
        self.box.set_sessions([])
        native = Path(self.box.bin, "tool-sessions")
        native.write_text(native.read_text().replace('print("boom", file=sys.stderr)', 'print("429 quota exceeded", file=sys.stderr)'))
        self.update(50, "order after quota")
        run = self.box.run("watch", STUB_BG_FAIL="1", ZUUBA_TEST_NOW=plus(1))
        self.assertEqual(run.json.get("inbox"), "dispatched", run)
        self.assertEqual(self.box.at(plus(2)).json["inbox"], "replied")

    def test_fences_tagged_turn_after_crash_before_driver_registration(self):
        tag = "zuuba-turn-" + uuid.uuid4().hex
        # The process belongs to this fixture and is detached like a real turn.
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", tag], start_new_session=True)
        self.addCleanup(child.wait)
        self.addCleanup(lambda: child.terminate() if child.poll() is None else None)
        ticket = Path(self.box.home, "manager-inbox-active.json")
        ticket.write_text(json.dumps({"id": 91, "driver": "codex", "launch_tag": tag}))
        self.assertTrue(self.box.at(plus(1), "lease", "pause").json["paused"])
        # Reap the child concurrently, just as the system reaps a detached worker.
        reaper = threading.Thread(target=child.wait)
        reaper.start()
        self.assertEqual(self.box.at(plus(2)).json["action"], "paused")
        reaper.join(timeout=2)
        self.assertIsNotNone(child.poll())
        self.assertEqual(json.loads(ticket.read_text()), {})

    def test_quota_resets_at_extends_backup_retry_and_cooldown(self):
        import datetime as dt
        reset_dt = dt.datetime.fromisoformat(T0) + dt.timedelta(hours=12)
        reset_epoch = int(reset_dt.timestamp())
        self.box.transcript(self.sid, [{
            "type": "assistant", "error": "rate_limit", "isApiErrorMessage": True,
            "quotaLimits": {"status": "rejected", "resetsAt": reset_epoch, "rateLimitType": "seven_day"},
            "message": {"content": [{"type": "text", "text": "You've hit your weekly limit"}]},
        }])
        run = self.box.at(plus(1))
        self.assertEqual(run.json.get("inbox"), "waiting", run)
        expected = (reset_dt + dt.timedelta(seconds=60)).isoformat()
        self.assertEqual(self.world.lease()["manager_inbox"]["retry_at"], expected)
        # Past default 15-minute cooldown, backup stays active instead of thrashing primary.
        self.assertEqual(self.box.at(plus(20)).json.get("inbox"), "waiting")

    def test_backup_manager_and_desktop_commands_see_checked_in_peer_sessions(self):
        self.quota()
        peer = with_all_tools(stand_ins(self.world.machine("macb")))
        peer.set_sessions([session("demo-w-peer", cwd=peer.repo, kind="background", status="working")])
        sid = str(uuid.uuid4())
        peer_codex = Path(peer.user_home, ".codex")
        peer.env["CODEX_HOME"] = str(peer_codex)
        locks = peer_codex / "thread-writer-locks"
        locks.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(peer_codex / "state_5.sqlite")) as db, db:
            db.execute("CREATE TABLE threads(id,cwd,name,archived,thread_source,originator)")
            db.execute("INSERT INTO threads VALUES(?,?,?,0,'user','Codex Desktop')",
                       (sid, peer.repo, "Peer desktop task"))
        with closing(sqlite3.connect(peer_codex / "thread_history_1.sqlite")) as db, db:
            db.execute("CREATE TABLE thread_turns(thread_id,rollout_ordinal,status)")
            db.execute("INSERT INTO thread_turns VALUES(?,1,'inProgress')", (sid,))

        with (locks / (sid + ".lock")).open("w") as live:
            fcntl.flock(live, fcntl.LOCK_EX)
            watch_b = peer.at(plus(1))
            self.assertEqual(watch_b.json["action"], "stand-by", watch_b)
            self.assertTrue(watch_b.json["checked_in"])

        # CLI `zuuba sessions` on maca includes macb's sessions; --local skips peers.
        sess = self.box.at(plus(2), "sessions").json
        self.assertEqual([m["machine"] for m in sess["other_machines"]], ["macb"])
        peer_names = {s["name"] for s in sess["other_machines"][0]["sessions"]}
        self.assertEqual(peer_names, {"demo-w-peer", "Peer desktop task"})
        self.assertNotIn("other_machines", self.box.at(plus(2), "sessions", "--local").json)

        # Backup manager turn receives macb under other_machines; lease stays free of titles.
        self.update(60, "What sessions are running on macb?")
        self.assertEqual(self.box.at(plus(2)).json["inbox"], "dispatched")
        self.assertEqual(self.box.at(plus(3)).json["inbox"], "replied")
        calls = [json.loads(line) for line in Path(self.box.env["STUB_DIR"], "codex.log").read_text().splitlines()]
        prompt = [args[-1] for args in calls if "exec" in args][-1]
        self.assertIn("macb", prompt)
        self.assertIn("Peer desktop task", prompt)
        self.assertIn("demo-w-peer", prompt)
        self.assertNotIn("Peer desktop task", json.dumps(self.world.lease()))

        # Direct progress command reports macb's desktop session without invoking AI.
        self.update(61, "session progress")
        self.assertEqual(self.box.at(plus(4)).json["inbox"], "desktop reply pending")
        self.assertEqual(self.box.at(plus(5)).json["inbox"], "replied")
        self.assertIn("macb · codex · Peer desktop task (working)", self.messages[-1]["text"])
        self.assertIn("Observed 3 min ago via check-in", self.messages[-1]["text"])

        # Direct stop targeting macb's desktop session goes to macb as an order for its watcher.
        self.update(62, "session stop Peer desktop task")
        sent = self.box.run("watch", ZUUBA_TEST_NOW=plus(6), ZUUBA_ORDER_WAIT_S="0")
        self.assertEqual(sent.json["inbox"], "desktop reply pending", sent)
        self.assertEqual(self.box.at(plus(7)).json["inbox"], "replied")
        self.assertIn("Sent to macb. Its watcher has not confirmed yet", self.messages[-1]["text"])
        import context
        import seal
        doc = self.world.ref("refs/zuuba/orders/macb")
        self.assertNotIn("Peer desktop task", json.dumps(doc))                    # sealed on the code host
        key = seal.project_key(context.load_driver("telegram", "chat_channel").shared_key(
            str(Path(self.box.dir, "telegram"))), "demo")
        posted = seal.unseal(key, "refs/zuuba/orders/macb", doc)["orders"]
        self.assertEqual([(o["op"], o["args"]) for o in posted], [("desktop", {"text": "session stop Peer desktop task"})])

        # Once macb's check-in ages past takeover_minutes (15 min), it drops out.
        stale_sess = self.box.at(plus(18), "sessions").json
        self.assertEqual(stale_sess["other_machines"], [])

    def test_reply_to_escalation_and_short_reply_route_without_answer_prefix(self):
        self.quota()
        self.box.run("delegate", "on")
        esc_path = Path(self.box.home, "escalations.json")
        esc_path.write_text(json.dumps({"items": {
            "q2ab": {
                "id": "q2ab", "machine": "maca", "provider": "antigravity",
                "session_id": "desk-1", "title": "Deploy And OTA", "cwd": self.box.repo,
                "event": "dialog", "summary": "Override both limits?",
                "status": "open", "created_at": T0, "expires_at": plus(60),
            },
        }}))
        routes_path = Path(self.box.home, "chat-routes.json")
        routes_path.write_text(json.dumps({"routes": {
            "77": {"kind": "escalation", "id": "q2ab", "title": "Deploy And OTA", "at": T0},
        }}))

        # Verify local open_escalations appear in `zuuba sessions` (not just peers).
        sess = self.box.at(plus(1), "sessions").json
        self.assertEqual([e["id"] for e in sess.get("open_escalations") or []], ["q2ab"])

        # Swipe-replying directly to the question message (id 77) routes to q2ab without AI!
        self.update(70, "Override both and release now", reply_to_message_id=77)
        self.assertEqual(self.box.at(plus(2)).json["inbox"], "desktop reply pending")
        self.assertEqual(self.box.at(plus(3)).json["inbox"], "replied")
        self.assertIn("Deploy And OTA", self.messages[-1]["text"])
        codex_log = Path(self.box.env["STUB_DIR"], "codex.log")
        self.assertNotIn('"exec"', codex_log.read_text() if codex_log.exists() else "")

        # Re-open a single escalation and answer with a bare short reply ("override both").
        esc_path.write_text(json.dumps({"items": {
            "q3cd": {
                "id": "q3cd", "machine": "maca", "provider": "antigravity",
                "session_id": "desk-2", "title": "Deploy And OTA", "cwd": self.box.repo,
                "event": "dialog", "summary": "Override both limits?",
                "status": "open", "created_at": plus(4), "expires_at": plus(60),
            },
        }}))
        self.update(71, "override both")
        self.assertEqual(self.box.at(plus(4)).json["inbox"], "desktop reply pending")
        self.assertEqual(self.box.at(plus(5)).json["inbox"], "replied")
        self.assertIn("Deploy And OTA", self.messages[-1]["text"])
        self.assertNotIn('"exec"', codex_log.read_text() if codex_log.exists() else "")
