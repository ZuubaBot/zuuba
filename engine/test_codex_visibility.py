"""Discovery of desktop chats reads only state, turn status and live writer locks."""

import fcntl
import importlib.util
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("desktop_codex", Path(__file__).resolve().parents[1] /
                                             "drivers" / "codex" / "driver.py")
codex = importlib.util.module_from_spec(spec)
spec.loader.exec_module(codex)


class CodexDesktopVisibility(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.tree = self.home / "project"
        self.locks = self.home / "thread-writer-locks"
        self.locks.mkdir()
        env = patch.dict(os.environ, CODEX_HOME=str(self.home))
        env.start()
        self.addCleanup(env.stop)
        with closing(sqlite3.connect(self.home / "state_5.sqlite")) as db, db:
            db.execute("CREATE TABLE threads(id, cwd, name, originator, thread_source, archived)")
        with closing(sqlite3.connect(self.home / "thread_history_1.sqlite")) as db, db:
            db.execute("CREATE TABLE thread_turns(thread_id, rollout_ordinal, status)")

    def chat(self, sid, *, locked=True, cwd=None, source="user", archived=0, latest="inProgress"):
        with closing(sqlite3.connect(self.home / "state_5.sqlite")) as db, db:
            db.execute("INSERT INTO threads VALUES(?,?,?,?,?,?)",
                       (sid, str(cwd or self.tree), "Title " + sid, "Codex Desktop", source, archived))
        with closing(sqlite3.connect(self.home / "thread_history_1.sqlite")) as db, db:
            db.executemany("INSERT INTO thread_turns VALUES(?,?,?)", [(sid, 1, "inProgress"), (sid, 2, latest)])
        handle = (self.locks / (sid + ".lock")).open("w")
        self.addCleanup(handle.close)
        if locked:
            fcntl.flock(handle, fcntl.LOCK_EX)

    def test_only_live_project_desktop_turns_are_visible(self):
        self.chat("active", cwd=self.tree / "subdir")
        self.chat("crashed", locked=False)
        self.chat("archived", archived=1)
        self.chat("loaded-idle", latest="completed")
        self.chat("aborted", latest="interrupted")
        self.chat("sibling", cwd=self.home / "project-two")
        self.chat("helper", source="subagent")
        rows = codex.external_sessions([str(self.tree)])
        self.assertEqual(rows, [dict(name="Title active", session_id="active", cwd=os.path.realpath(self.tree / "subdir"),
                                     state="working", kind="interactive")])

    def test_unreadable_inventory_is_distinct_from_empty(self):
        self.assertEqual(codex.external_sessions([str(self.tree)]), [])
        self.chat("active")
        (self.home / "thread_history_1.sqlite").unlink()
        with self.assertRaises(RuntimeError):
            codex.external_sessions([str(self.tree)])
        self.assertFalse((self.home / "thread_history_1.sqlite").exists())

    def test_checkpointed_wal_database_without_shm_is_readable(self):
        self.chat("wal-active")
        with closing(sqlite3.connect(self.home / "state_5.sqlite")) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        for suffix in ("-wal", "-shm"):
            sidecar = self.home / ("state_5.sqlite" + suffix)
            if sidecar.exists():
                sidecar.unlink()
        rows = codex.external_sessions([str(self.tree)])
        self.assertEqual([r["session_id"] for r in rows], ["wal-active"])
