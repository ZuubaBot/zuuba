"""Read visible Antigravity updates and control one enrolled conversation at its next invocation."""
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("agy_desktop_progress", Path(__file__).resolve().parents[1] /
                                             "drivers" / "antigravity" / "driver.py")
driver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(driver)


class DesktopProgress(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.base = self.home / "desktop"
        self.root = str(self.home / "project")
        self.sid = "134d089d-0459-4deb-adea-57fdbbc67d5e"
        self.session = dict(session_id=self.sid, cwd=self.root, state="working", desktop_store=str(self.base))
        self.transcript = self.base / "brain" / self.sid / ".system_generated" / "logs" / "transcript.jsonl"
        self.transcript.parent.mkdir(parents=True)
        self.transcript.touch()
        self.env = patch.dict(driver.os.environ, ANTIGRAVITY_CONFIG_DIR=str(self.home / "config"),
                              ZUUBA_ANTIGRAVITY_DATA=str(self.base))
        self.env.start()
        self.addCleanup(self.env.stop)

    def hook(self, n=1, event="PreInvocation", **kwargs):
        return driver.desktop_hook(dict(dict(hookEventName=event, conversationId=self.sid,
                                workspacePaths=[self.root], transcriptPath=str(self.transcript),
                                invocationNum=n, lastUserInput="request"), **kwargs))

    def test_a_showing_question_or_an_idle_turn_says_there_is_no_way_in(self):
        # ask_question blocks its turn with no hook until it returns; an ended turn takes no message from outside.
        waiting = driver.desktop_unavailable(dict(self.session, state="waiting"), "send")
        self.assertIn("showing a question", waiting)
        self.assertIn("Antigravity Remote Control", waiting)
        self.assertEqual(driver.desktop_actions(dict(self.session, state="waiting")), [])
        self.assertIn("turn has ended", driver.desktop_unavailable(dict(self.session, state="idle"), "send"))
        self.assertIn("no recent control hook check-in", driver.desktop_unavailable(self.session, "send"))
        self.hook()
        self.assertIsNone(driver.desktop_unavailable(self.session, "send"))

    def test_progress_uses_latest_visible_assistant_text(self):
        rows = [dict(type="USER_INPUT", content="private prompt"), dict(type="PLANNER_RESPONSE", thinking="private"),
                dict(type="PLANNER_RESPONSE", content="Finished checks. " * 70, created_at="2026-12-07T11:00:00Z"),
                dict(type="GENERIC", content="private raw output")]
        self.transcript.write_text("".join(json.dumps(row) + "\n" for row in rows))
        result = driver.desktop_progress(self.session)
        self.assertTrue(result["summary"].startswith("Finished checks."))
        self.assertLessEqual(len(result["summary"]), 600)
        self.assertEqual(result["updated_at"], rows[2]["created_at"])
        self.assertIsNone(driver.desktop_progress(dict(self.session, session_id="../../outside"))["summary"])

    def test_reports_only_question_text_and_skips_previous_turn(self):
        row = dict(type="PLANNER_RESPONSE", tool_calls=[{"name": "ask_question", "args": {
            "questions": [{"question": "Which label?", "context": "private metadata"}]}}])
        self.transcript.write_text(json.dumps(row))
        self.assertEqual(driver.desktop_progress(self.session)["summary"], "Asked: Which label?")
        with self.transcript.open("a") as f:
            f.write("\n" + json.dumps({"type": "USER_INPUT", "content": "fresh request"}))
        self.assertIsNone(driver.desktop_progress(self.session)["summary"])

    def test_parses_json_string_questions_clears_when_answered_and_falls_back_to_focus(self):
        ask_row = {
            "step_index": 10, "type": "PLANNER_RESPONSE", "created_at": "2026-12-08T16:59:00Z",
            "tool_calls": [{"name": "ask_question", "args": {
                "questions": json.dumps([{"question": "How should we proceed?"}])}}],
        }
        self.transcript.write_text(json.dumps(ask_row) + "\n")
        self.assertEqual(driver.desktop_progress(self.session)["summary"], "Asked: How should we proceed?")
        ask = driver.asking(self.sid)
        self.assertEqual(ask["kind"], "question_dialog")
        self.assertEqual(ask["questions"][0]["question"], "How should we proceed?")

        # Once answered via GENERIC step, asking clears and progress uses update_focus if no prose yet.
        with self.transcript.open("a") as f:
            f.write(json.dumps({"step_index": 11, "type": "GENERIC", "content": "A1: Option 1"}) + "\n")
            f.write(json.dumps({
                "step_index": 12, "type": "PLANNER_RESPONSE", "created_at": "2026-12-08T17:00:00Z",
                "tool_calls": [{"name": "update_focus", "args": {"focus": "\"Running unit tests\""}}],
            }) + "\n")
        self.assertIsNone(driver.asking(self.sid))
        prog = driver.desktop_progress(self.session)
        self.assertEqual(prog["summary"], "Running unit tests")
        self.assertEqual(prog["updated_at"], "2026-12-08T17:00:00Z")

    def test_focus_update_after_initial_prose_advances_progress_chronologically(self):
        rows = [
            {"step_index": 0, "type": "PLANNER_RESPONSE", "created_at": "2026-12-08T17:00:00Z", "content": "Starting."},
            {"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": "2026-12-08T17:15:00Z",
             "tool_calls": [{"name": "update_focus", "args": {"focus": "\"Running migration checks\""}}]},
        ]
        self.transcript.write_text("".join(json.dumps(r) + "\n" for r in rows))
        prog = driver.desktop_progress(self.session)
        self.assertEqual(prog["summary"], "Running migration checks")
        self.assertEqual(prog["updated_at"], "2026-12-08T17:15:00Z")

    def test_turn_status_preserves_killed_reads_checkpointed_wal_and_rejects_traversal(self):
        import sqlite3
        from contextlib import closing
        index = self.base / "conversation_summaries.db"
        with closing(sqlite3.connect(index)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE conversation_summaries (conversation_id, status, not_fully_idle, killed)")
            db.execute("INSERT INTO conversation_summaries VALUES (?, 'CASCADE_RUN_STATUS_IDLE', 0, 1)", (self.sid,))
            db.commit()
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        for suf in ("-wal", "-shm"):
            sidecar = self.base / ("conversation_summaries.db" + suf)
            if sidecar.exists():
                sidecar.unlink()
        self.transcript.write_text(json.dumps({
            "step_index": 0, "type": "PLANNER_RESPONSE", "created_at": "2026-12-08T17:00:00Z",
            "tool_calls": [{"name": "ask_question", "args": {"questions": json.dumps([{"question": "Ship?"}])}}],
        }) + "\n")
        st = driver.desktop_turn_status(self.session)
        self.assertEqual(st["status"], "interrupted")
        bad = driver.desktop_turn_status(dict(self.session, session_id="../../escape"))
        self.assertIsNone(bad["summary"])

    def test_only_enrolled_session_consumes_once(self):
        self.assertEqual(driver.desktop_actions(self.session), [])
        self.assertEqual(self.hook(), {})
        self.assertEqual(driver.desktop_actions(self.session), ["send", "stop"])
        self.assertEqual(driver.desktop_actions(dict(self.session, cwd=self.root + "-other")), [])
        self.assertTrue(driver.desktop_control(self.session, "send", "review now")["ok"])
        self.assertFalse(driver.desktop_control(self.session, "stop", "")["ok"])
        self.assertEqual(self.hook(), {})  # repeated invocation cannot lose the queued instruction
        captured = []
        def take():
            captured.append(self.hook(2))
        threads = [threading.Thread(target=take), threading.Thread(target=take)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertCountEqual(captured, [{}, {"injectSteps": [{"userMessage": "review now"}]}])

    def test_stop_is_scoped_to_same_turn_and_expires(self):
        self.hook()
        self.assertTrue(driver.desktop_control(self.session, "stop", "")["ok"])
        self.assertEqual(self.hook(0), {})
        self.assertTrue(driver.desktop_control(self.session, "stop", "")["ok"])
        self.assertEqual(self.hook(1)["terminationBehavior"], "terminate")
        self.hook(2)
        self.assertTrue(driver.desktop_control(self.session, "send", "expired")["ok"])
        with patch.object(driver.time, "time", return_value=driver.time.time() + 601):
            self.assertEqual(driver.desktop_actions(self.session), [])
            self.assertEqual(self.hook(3), {})
        self.hook(event="Stop")
        self.assertEqual(driver.desktop_actions(self.session), [])

    def test_delivery_to_a_different_workspace_or_prompt_is_refused(self):
        self.hook()
        self.assertTrue(driver.desktop_control(self.session, "send", "old context")["ok"])
        self.assertEqual(self.hook(2, workspacePaths=[self.root + "-other"]), {})
        self.hook(3)
        self.assertTrue(driver.desktop_control(self.session, "stop", "")["ok"])
        self.assertEqual(self.hook(4, lastUserInput="a fresh request"), {})
