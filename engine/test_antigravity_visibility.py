"""Only open or running Antigravity conversations in this project are visible."""
import importlib.util
import json
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

driver_path = Path(__file__).resolve().parents[1] / "drivers/antigravity/driver.py"
spec = importlib.util.spec_from_file_location("visibility_antigravity", driver_path)
driver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(driver)


class ExternalSessions(unittest.TestCase):
    def test_live_desktop_running_list_and_open_chats_are_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            tree = base / "project space"
            (base / "presence").mkdir()
            index = base / "conversation_summaries.db"
            with closing(sqlite3.connect(index)) as db:
                db.execute("CREATE TABLE conversation_summaries "
                           "(conversation_id, title, workspace_uris, status, not_fully_idle, parent_conversation_id, killed)")

                def add(sid, path, *, running=False, bg=0, parent="", killed=0):
                    db.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?)",
                               (sid, sid, json.dumps([path.as_uri()]), "CASCADE_RUN_STATUS_" +
                                ("RUNNING" if running else "IDLE"), bg, parent, killed))
                add("open", tree)
                add("in-background", tree / "subfolder", bg=1)
                add("still-running", tree, running=True)
                add("child", tree, running=True, parent="in-background")
                add("old", tree)
                add("sibling", base / "project space-other", bg=1)
                add("unrelated-process", tree)
                add("killed", tree, bg=1, killed=1)
                db.commit()

            listing = "\n".join(["p100", "clanguage_server", "n" + str(index), "n" + str(base / "presence/open.lock"),
                                 "p101", "cbackup", "n" + str(base / "presence/unrelated-process.lock")])
            with patch.object(driver, "_data_dirs", return_value=[str(base)]), patch.object(driver.subprocess, "run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, listing, "")
                rows = driver.external_sessions([str(tree)])
                self.assertEqual({(r["name"], r["state"]) for r in rows},
                                 {("open", "idle"), ("in-background", "working"), ("still-running", "working")})
                self.assertEqual({r["cwd"] for r in rows}, {str(tree), str(tree / "subfolder")})
                cmd = run.call_args.args[0]
                self.assertIn("-w", cmd)
                self.assertIn("-a", cmd)
                self.assertIn("language_server", cmd)
                # An open unanswered ask_question marks the session as waiting.
                tpath = base / "brain" / "still-running" / ".system_generated" / "logs" / "transcript.jsonl"
                tpath.parent.mkdir(parents=True)
                tpath.write_text(json.dumps({
                    "step_index": 1, "type": "PLANNER_RESPONSE",
                    "tool_calls": [{"name": "ask_question", "args": {
                        "questions": json.dumps([{"question": "Deploy now?"}])}}],
                }) + "\n")
                rows_wait = driver.external_sessions([str(tree)])
                by_name = {r["name"]: r for r in rows_wait}
                self.assertEqual(by_name["still-running"]["state"], "waiting")
                self.assertEqual(by_name["still-running"]["waiting_for"], "question")
                # Killing the app can leave the exact same Running flags and files on disk.
                run.return_value = subprocess.CompletedProcess([], 1, "", "")
                self.assertEqual(driver.external_sessions([str(tree)]), [])
