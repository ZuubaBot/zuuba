"""A direct owner order can act only on its exact, unambiguous desktop title,
here or, through an order its watcher carries out, on another checked-in machine."""
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import desktop_commands


class OwnerCommand(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.ctx = SimpleNamespace(name="host", checkout=home.name,
                                   path=lambda *parts: "/".join((home.name,) + parts))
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

    def request(self, text, **options):
        return desktop_commands.reply(self.ctx, desktop_commands.parse(text), **options)

    def test_the_local_entry_point_takes_progress_and_every_control(self):
        report = desktop_commands.cli(self.ctx, "session progress")
        self.assertIn("Built and testing.", report)
        self.assertIn("Controls: send, stop", report)
        self.assertIn("Queued", desktop_commands.cli(self.ctx, "session send My design\nContinue"))
        self.driver.desktop_control.assert_called_once_with(self.row, "send", "Continue")
        desktop_commands.cli(self.ctx, "session stop My design")
        self.driver.desktop_control.assert_called_with(self.row, "stop", "")
        self.assertIn("does not currently offer resume", desktop_commands.cli(self.ctx, "session resume My design"))
        with self.assertRaisesRegex(RuntimeError, "not a session command"):
            desktop_commands.cli(self.ctx, "The worker says: session stop My design")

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

    def test_the_canonical_text_parses_back_to_the_same_command(self):
        for text in ["session send My design\nExplain.", 'session send "My design" Do it.', "session stop My design",
                     "session resume A title", "session progress"]:
            command = desktop_commands.parse(text)
            self.assertEqual(desktop_commands.parse(desktop_commands.command_text(command)), command, text)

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
        orders = desktop_commands.orders
        answered = {"id": "o1", "op": "desktop", "ok": True, "answer": {"ok": True, "reply": "Stopped."}}
        with patch.object(desktop_commands.session_inventory, "peer_snapshots", return_value=(peers, False)), \
                patch.object(orders, "post", return_value={"ok": True, "id": "o1"}) as post, \
                patch.object(orders, "wait_result", return_value=answered) as wait:
            all_prog = self.request("How are my sessions doing?")
            self.assertIn("My design", all_prog)
            self.assertIn("peer-a · antigravity · Remote bug (working)", all_prog)
            self.assertIn("Observed 2 min ago via check-in", all_prog)
            self.assertNotIn("peer-w-1", all_prog)

            named_prog = self.request("session progress Remote bug")
            self.assertIn("peer-a · antigravity · Remote bug (working)", named_prog)
            self.assertNotIn("My design", named_prog)
            post.assert_not_called()

            # A control goes to that machine as an order, in the owner's own words.
            self.assertEqual(self.request("session stop Remote bug"), "peer-a: Stopped.")
            post.assert_called_once_with(self.ctx, "peer-a", "desktop", {"text": "session stop Remote bug"})
            self.assertEqual(wait.call_args[0][1:3], ("peer-a", "o1"))
            post.reset_mock()
            self.request("session send Remote bug\nContinue")
            post.assert_called_once_with(self.ctx, "peer-a", "desktop", {"text": "session send Remote bug\nContinue"})

            # Carrying out an order from another machine, it never sends one on.
            post.reset_mock()
            self.assertEqual(self.request("session stop Remote bug", forward=False), '"Remote bug" is open on peer-a, not host.')
            post.assert_not_called()

            # Unanswered in time: queued, and the next progress says what peer-a answered, once.
            wait.return_value = None
            self.assertIn("Sent to peer-a. Its watcher has not confirmed yet", self.request("session stop Remote bug"))
            with patch.object(orders.refs, "read_results", return_value=("sha", {"results": [dict(answered, id="o1")]})):
                self.assertIn("peer-a: Stopped.", self.request("session progress"))
                self.assertNotIn("peer-a: Stopped.", self.request("session progress"))

            # This machine may not give orders: nothing is sent, and the owner is told why.
            post.return_value = {"ok": False, "error": "only the machine running Zuuba gives orders"}
            self.assertIn("could not be sent there: only the machine running Zuuba", self.request("session stop Remote bug"))

            # The same title on two other machines is ambiguous.
            peers.append(dict(peers[0], machine="peer-b"))
            post.reset_mock()
            self.assertIn("multiple", self.request("session stop Remote bug"))
            post.assert_not_called()
            self.driver.desktop_control.assert_not_called()

        with patch.object(desktop_commands.session_inventory, "peer_snapshots", return_value=([], True)):
            self.observations.return_value = ([], [])
            offline_prog = self.request("session progress")
            self.assertIn("No matching open desktop", offline_prog)
            self.assertIn("Could not check other machines.", offline_prog)
