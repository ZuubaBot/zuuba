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

    def test_checkin_payload_omits_private_fields_and_caps_count(self):
        with tempfile.TemporaryDirectory() as tree:
            tree = os.path.realpath(tree)
            many = [
                {"name": f"Chat {i}\nwith newline", "session_id": f"sid-{i}", "kind": "interactive",
                 "state": "working", "pid": 900 + i, "cwd": tree, "summary": "secret transcript"}
                for i in range(session_inventory.MAX_PEER_SESSIONS + 3)
            ]
            driver = SimpleNamespace(sessions=lambda: [], external_sessions=lambda trees: many)
            ctx = SimpleNamespace(checkout=tree, name="local", manager="manager", relay_prefix="relay-",
                                  ours=lambda name: False, ai_drivers=lambda: [("provider", driver)])
            with patch.object(session_inventory.capacity, "linked_worktrees", return_value=[tree]):
                payload = session_inventory.checkin_payload(ctx)
        self.assertEqual(len(payload["sessions"]), session_inventory.MAX_PEER_SESSIONS)
        self.assertEqual(payload["sessions_truncated"], 3)
        first = payload["sessions"][0]
        self.assertEqual(set(first.keys()), {"name", "provider", "state", "kind", "source"})
        self.assertEqual(first["name"], "Chat 0 with newline")
        self.assertEqual(first["source"], "desktop")
        self.assertNotIn("secret transcript", str(payload))
        self.assertNotIn("sid-0", str(payload))
        self.assertNotIn(tree, str(payload))

    def test_peer_snapshots_filters_stale_self_and_marks_legacy_peers_unavailable(self):
        import datetime as dt

        now = dt.datetime(2026, 12, 8, 12, 0, 0, tzinfo=dt.timezone.utc)
        checkins = [
            {"host": "local", "at": now.isoformat(), "role": "main", "install_id": "id-local", "sessions": []},
            {"host": "renamed-self", "at": now.isoformat(), "role": "main", "install_id": "id-local", "sessions": []},
            {"host": "peer-old-name", "at": (now - dt.timedelta(seconds=40)).isoformat(), "role": "standby",
             "install_id": "id-peer", "sessions": [{"name": "Old", "provider": "p", "state": "working",
                                                    "kind": "interactive", "source": "desktop"}]},
            {"host": "peer-new", "at": (now - dt.timedelta(seconds=10)).isoformat(), "role": "standby",
             "install_id": "id-peer", "sessions": [{"name": "Fresh", "provider": "p", "state": "working",
                                                    "kind": "interactive", "source": "desktop"}],
             "sessions_unavailable": []},
            {"host": "legacy-peer", "at": (now - dt.timedelta(seconds=30)).isoformat(), "role": "standby",
             "install_id": "id-legacy"},
            {"host": "stale-peer", "at": (now - dt.timedelta(minutes=20)).isoformat(), "role": "standby",
             "install_id": "id-stale", "sessions": []},
        ]
        ctx = SimpleNamespace(checkout="/repo", name="local", stale_s=900, state=lambda: {"install_id": "id-local"})
        with patch.object(session_inventory.refs, "fetch_checkins", return_value=checkins), \
             patch.object(session_inventory, "now_utc", return_value=now):
            peers, unavail = session_inventory.peer_snapshots(ctx)
        self.assertFalse(unavail)
        self.assertEqual([p["machine"] for p in peers], ["peer-new", "legacy-peer"])
        self.assertEqual(peers[0]["sessions"][0]["name"], "Fresh")
        self.assertEqual(peers[0]["unavailable"], [])
        self.assertEqual(peers[1]["sessions"], [])
        self.assertEqual(peers[1]["unavailable"], [{"provider": "peer", "source": "check-in"}])
        self.assertIn("note", peers[1])

        with patch.object(session_inventory.refs, "fetch_checkins", side_effect=RuntimeError("offline")):
            peers_off, unavail_off = session_inventory.peer_snapshots(ctx)
        self.assertEqual(peers_off, [])
        self.assertTrue(unavail_off)
