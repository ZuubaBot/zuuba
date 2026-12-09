"""A direct owner order can act only on its exact, unambiguous desktop title."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import desktop_commands


class OwnerCommand(unittest.TestCase):
    def setUp(self):
        self.ctx = SimpleNamespace(name="host")
        self.driver = Mock()
        self.driver.desktop_actions.return_value = ["send", "stop"]
        self.driver.desktop_progress.return_value = {"summary": "Built and testing."}
        self.driver.desktop_control.return_value = {"ok": True, "detail": "Queued for this session."}
        self.row = {"name": "My design", "state": "working", "session_id": "stable"}
        self.rows = [("tool", self.driver, "desktop", self.row)]
        obs = patch.object(desktop_commands.session_inventory, "observations", return_value=(self.rows, []))
        self.observations = obs.start()
        self.addCleanup(obs.stop)
        budget = patch.object(desktop_commands.spend, "budget_report", return_value={"dispatch_allowed": True})
        self.budget = budget.start()
        self.addCleanup(budget.stop)

    def request(self, text):
        return desktop_commands.reply(self.ctx, desktop_commands.parse(text))

    def test_local_entry_point_cannot_dispatch_a_control(self):
        report = desktop_commands.cli(self.ctx, "session progress")
        self.assertIn("Built and testing.", report)
        self.assertIn("progress only", report)
        self.driver.desktop_actions.assert_not_called()
        for request in ["session send My design\nContinue", "session stop My design", "session resume My design"]:
            with self.assertRaisesRegex(RuntimeError, "paired"):
                desktop_commands.cli(self.ctx, request)
        self.driver.desktop_control.assert_not_called()

    def test_progress_and_send_on_exact_target(self):
        self.assertIn("Built and testing.", self.request("session progress"))
        self.driver.desktop_control.assert_not_called()
        self.assertIn("Queued", self.request("session send My design\nExplain the change."))
        self.driver.desktop_control.assert_called_once_with(self.row, "send", "Explain the change.")
        self.driver.desktop_control.reset_mock()
        self.assertIn("Queued", self.request('session send "My design" Single-line instruction.'))
        self.driver.desktop_control.assert_called_once_with(self.row, "send", "Single-line instruction.")

    def test_no_target_partial_title_duplicate_or_unavailable_do_not_dispatch(self):
        for text in ["session stop", "session stop design", "session resume My design", "session send My design"]:
            self.request(text)
        self.rows.append(("other", self.driver, "desktop", dict(self.row, session_id="second")))
        self.assertIn("multiple", self.request("session stop My design"))
        self.observations.return_value = (self.rows[:1], [{"provider":"unknown","source":"desktop"}])
        self.assertIn("could not verify", self.request("session stop My design"))
        self.driver.desktop_control.assert_not_called()

    def test_spent_budget_allows_progress_and_stop(self):
        self.budget.return_value = {"dispatch_allowed": False}
        self.assertIn("budget", self.request("session send My design\nDo more."))
        self.assertIn("Built and testing.", self.request("How are my sessions doing?"))
        self.driver.desktop_control.assert_not_called()
        self.request("session stop My design")
        self.driver.desktop_control.assert_called_once_with(self.row, "stop", "")

    def test_only_direct_commands_are_parsed(self):
        self.assertIsNone(desktop_commands.parse("The worker says: session stop My design"))
        self.assertIsNone(desktop_commands.parse(None))
        self.assertIn("one line", self.request("session stop My design\nthen resume"))
        self.driver.desktop_control.assert_not_called()

    def test_progress_and_control_handle_remote_peer_desktop_sessions(self):
        peers = [{
            "machine": "peer-a",
            "age_s": 125,
            "sessions": [
                {"name": "Remote bug", "provider": "antigravity", "state": "working",
                 "kind": "interactive", "source": "desktop"},
                {"name": "peer-w-1", "provider": "claude-code", "state": "working",
                 "kind": "background", "source": "sessions"},
            ],
            "unavailable": [],
        }]
        with patch.object(desktop_commands.session_inventory, "peer_snapshots", return_value=(peers, False)):
            all_prog = self.request("How are my sessions doing?")
            self.assertIn("My design", all_prog)
            self.assertIn("peer-a · antigravity · Remote bug (working)", all_prog)
            self.assertIn("Observed 2 min ago via check-in", all_prog)
            self.assertNotIn("peer-w-1", all_prog)

            named_prog = self.request("session progress Remote bug")
            self.assertIn("peer-a · antigravity · Remote bug (working)", named_prog)
            self.assertNotIn("My design", named_prog)

            stop_remote = self.request("session stop Remote bug")
            self.assertIn('"Remote bug" is open on peer-a, not host.', stop_remote)
            self.assertIn('move to peer-a', stop_remote)
            self.driver.desktop_control.assert_not_called()

            send_remote = self.request("session send Remote bug\nContinue")
            self.assertIn('"Remote bug" is open on peer-a, not host.', send_remote)
            self.driver.desktop_control.assert_not_called()

        with patch.object(desktop_commands.session_inventory, "peer_snapshots", return_value=([], True)):
            self.observations.return_value = ([], [])
            offline_prog = self.request("session progress")
            self.assertIn("No matching open desktop", offline_prog)
            self.assertIn("Could not check other machines.", offline_prog)
