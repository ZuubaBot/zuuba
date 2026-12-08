"""Desktop progress and same-session queueing, isolated from real chats."""
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_codex_visibility import codex


class DesktopProgress(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.row = {"session_id": "c7353026-fafc-4f7e-bf7c-c4f953d9867e", "cwd": str(self.home)}
        env = patch.dict(os.environ, CODEX_HOME=str(self.home))
        env.start()
        self.addCleanup(env.stop)
        self.db = sqlite3.connect(self.home / "thread_history_1.sqlite")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE thread_turns(thread_id, turn_id, rollout_ordinal, status);
            CREATE TABLE thread_items(thread_id, turn_id, item_type, rollout_ordinal, item_json);
        """)
        self.sid = self.row["session_id"]
        self.db.executemany("INSERT INTO thread_turns VALUES(?,?,?,?)", [
            (self.sid, "earlier", 1, "completed"), (self.sid, "current", 2, "inProgress")])
        self.db.commit()

    def item(self, n, kind, turn="current", **data):
        self.db.execute("INSERT INTO thread_items VALUES(?,?,?,?,?)",
                        (self.sid, turn, kind, n, json.dumps(dict(type=kind, **data))))
        self.db.commit()

    def test_reports_only_visible_updates_from_the_selected_current_turn(self):
        self.item(1, "agentMessage", turn="earlier", text="earlier private task")
        self.item(2, "userMessage", text="owner prompt")
        self.item(3, "reasoning", text="reasoning")
        self.item(4, "commandExecution", text="tool output")
        self.item(5, "agentMessage", text="withheld", moderation={"moderated": True})
        self.assertIsNone(codex.desktop_progress(self.row)["summary"])
        self.item(6, "plan", text="Testing the repair")
        self.assertEqual(codex.desktop_progress(self.row)["summary"], "Testing the repair")
        self.item(7, "agentMessage", phase="commentary", text="Progress " * 200)
        self.assertEqual(len(codex.desktop_progress(self.row)["summary"]), 600)
        self.item(8, "agentMessage", text="", questions=[{"title":"Which version?"}])
        self.assertEqual(codex.desktop_progress(self.row)["summary"], "Which version?")
        self.item(9, "agentMessage", text="internal", phase="analysis")
        self.assertEqual(codex.desktop_progress(self.row)["summary"], "Which version?")
        ask = codex.asking(self.sid)
        self.assertEqual(ask["kind"], "question_dialog")
        self.assertEqual(ask["questions"][0]["title"], "Which version?")

    def test_asking_reads_checkpointed_wal_without_shm(self):
        self.item(0, "agentMessage", text="", questions=[{"title": "WAL question?"}])
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.db.close()
        for suf in ("-wal", "-shm"):
            sidecar = self.home / ("thread_history_1.sqlite" + suf)
            if sidecar.exists():
                sidecar.unlink()
        ask = codex.asking(self.sid)
        self.assertEqual(ask["kind"], "question_dialog")
        self.assertEqual(ask["questions"][0]["title"], "WAL question?")
        self.assertTrue(ask["call_id"].endswith(":0"))

    def test_turn_status_reports_completed_and_failed_outcomes(self):
        self.item(1, "agentMessage", phase="final_answer", text="Deployed cleanly.")
        self.db.execute("UPDATE thread_turns SET status='completed' WHERE turn_id='current'")
        self.db.commit()
        done = codex.desktop_turn_status(self.row)
        self.assertEqual(done["status"], "completed")
        self.assertEqual(done["summary"], "Deployed cleanly.")
        self.db.execute("UPDATE thread_turns SET status='failed' WHERE turn_id='current'")
        self.db.commit()
        failed = codex.desktop_turn_status(self.row)
        self.assertEqual(failed["status"], "failed")

    def test_queues_literal_message_only_for_still_active_uuid(self):
        msg = "--resume this task"
        result = subprocess.CompletedProcess([], 0, stdout="queued", stderr="")
        with patch.object(codex, "external_sessions", return_value=[self.row]), patch.object(
                codex.subprocess, "run", return_value=result) as run:
            self.assertTrue(codex.desktop_control(self.row, "send", msg)["ok"])
            self.assertEqual(run.call_args.args[0], [codex.binary(), "queue", "--thread", self.sid, "--message=" + msg])
        with patch.object(codex, "external_sessions", return_value=[]), patch.object(codex.subprocess, "run") as run:
            self.assertFalse(codex.desktop_control(self.row, "send", msg)["ok"])
            run.assert_not_called()

    def test_reports_queue_capability_from_the_installed_cli(self):
        with patch.object(codex.subprocess, "run", return_value=subprocess.CompletedProcess(
                [], 0, stdout="Usage: codex queue --thread <THREAD> --message <TEXT>", stderr="")):
            self.assertEqual(codex.desktop_actions(self.row), ["send"])
        with patch.object(codex.subprocess, "run", side_effect=OSError()):
            self.assertEqual(codex.desktop_actions(self.row), [])
