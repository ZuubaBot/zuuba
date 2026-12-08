"""Reporting a resumed desktop chat must not resurrect finished CLI workers."""
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import session_inventory


class SessionInventory(unittest.TestCase):
    def test_closed_registry_entries_do_not_hide_a_live_desktop_turn(self):
        with tempfile.TemporaryDirectory() as tree:
            tree = os.path.realpath(tree)

            def row(name, sid, **changes):
                return dict({"name": name, "session_id": sid, "kind": "bg", "state": "idle",
                             "pid": None, "cwd": tree}, **changes)

            driver = SimpleNamespace(
                sessions=lambda: [row("closed worker", "closed"), row("old name", "resumed"),
                                  row("managed title", "running", state="working", pid=123),
                                  row("manager-inbox-1", "internal")],
                external_sessions=lambda trees: [row("Live desktop", "resumed", kind="interactive", state="working"),
                                                 row("Live desktop", "running", kind="interactive", state="working"),
                                                 row("Private turn", "internal", kind="interactive", state="working")])
            ctx = SimpleNamespace(checkout=tree, name="local", manager="manager", relay_prefix="relay-",
                                  ours=lambda name: False, ai_drivers=lambda: [("provider", driver)])
            with patch.object(session_inventory.capacity, "linked_worktrees", return_value=[tree]):
                result = session_inventory.snapshot(ctx)
        self.assertEqual([s["name"] for s in result["sessions"]], ["Live desktop", "Live desktop"])

    def test_unavailable_source_is_distinct_from_an_empty_inventory(self):
        def unavailable(trees):
            raise RuntimeError("desktop index unavailable")

        driver = SimpleNamespace(sessions=lambda: [], external_sessions=unavailable)
        ctx = SimpleNamespace(checkout="/project", name="local", ai_drivers=lambda: [("provider", driver)])
        with patch.object(session_inventory.capacity, "linked_worktrees", return_value=["/project"]):
            result = session_inventory.snapshot(ctx)
        self.assertEqual(result["sessions"], [])
        self.assertEqual(result["unavailable"], [{"source": "desktop", "provider": "provider"}])
