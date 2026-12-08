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
