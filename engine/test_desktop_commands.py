"""A direct owner order can act only on its exact, unambiguous desktop title,
here or, through an order its watcher carries out, on another checked-in machine."""
import json
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import desktop_commands
import seal

SHARED = b"s" * 32


class OwnerCommand(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.ctx = SimpleNamespace(name="host", checkout=home.name, slug="demo", chat_dir=home.name,
                                   chat=SimpleNamespace(shared_key=lambda _state_dir: SHARED),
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

    def test_a_send_to_a_question_its_hook_holds_is_the_owners_answer(self):
        with patch.object(desktop_commands.delegate, "open_escalation_for", return_value="q2ab") as found, \
                patch.object(desktop_commands.delegate, "handle_owner_reply",
                             return_value={"ok": True, "reply": "Delivered your answer to **My design** on host."}) as answer:
            self.assertIn("Delivered your answer", self.request("session send My design\nApprove option 1."))
        found.assert_called_once_with(self.ctx, "tool", "stable", "My design")
        answer.assert_called_once_with(self.ctx, "q2ab", "Approve option 1.")
        self.driver.desktop_control.assert_not_called()

    def test_a_session_the_tool_cannot_reach_says_why_at_once(self):
        self.driver.desktop_actions.return_value = []
        self.driver.desktop_unavailable.return_value = "it is showing a question. Answer it in the app there."
        reply = self.request("session send My design\nApprove.")
        self.assertEqual(reply, 'tool cannot take send for "My design" on host: it is showing a question. '
                                "Answer it in the app there. Nothing was sent.")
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
            ref = "refs/zuuba/results/peer-a"
            sealed = seal.seal(seal.project_key(SHARED, "demo"), ref, {"results": [answered]})
            with patch.object(orders.refs, "read_results", return_value=("sha", sealed)), \
                    patch.object(orders.refs, "read_orders", return_value=(None, None)):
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

    def remote(self):
        """Remote bug is open on peer-a only; this machine holds the lease and may send it there."""
        self.observations.return_value = ([], [])
        self.ctx.__dict__.update(stale_s=900, state=lambda: {"install_id": "i-host"})
        peers = [{"machine": "peer-a", "age_s": 5, "unavailable": [],
                  "sessions": [{"name": "Remote bug", "provider": "tool", "state": "working", "source": "desktop"}]}]
        lease = {"holder": "host", "holder_install": "i-host", "term": 2}
        checkins = [{"host": "peer-a", "install_id": "i-peer", "at": desktop_commands.orders.now_utc().isoformat()}]
        return [patch.object(desktop_commands.session_inventory, "peer_snapshots", return_value=(peers, False)),
                patch.multiple(desktop_commands.orders.refs, read=Mock(return_value=("l1", lease)),
                               fetch_checkins=Mock(return_value=checkins),
                               read_orders=Mock(return_value=(None, None)), write_orders=Mock())]

    def sent(self):
        try:
            with open(self.ctx.path("orders-sent.json")) as fh:
                return [(r["machine"], r["title"], r["action"]) for r in json.load(fh).values()]
        except FileNotFoundError:
            return []

    def test_a_command_whose_push_the_code_host_did_not_confirm_is_said_to_be_possibly_sent(self):
        refs = desktop_commands.orders.refs
        peers, origin = self.remote()
        with peers, origin:
            refs.write_orders.side_effect = refs.Unconfirmed("cannot reach origin: no answer within 1 s")
            said = self.request("session stop Remote bug")
            self.assertIn("may have been sent", said)
            self.assertNotIn("No command was sent", said)
            self.assertEqual(self.sent(), [("peer-a", "Remote bug", "stop")])   # session progress settles it
            # A call that fails before the push sends nothing, and says so.
            refs.read_orders.side_effect = RuntimeError("cannot reach origin: no answer within 1 s")
            self.assertIn("No command was sent", self.request("session stop Remote bug"))
            self.assertEqual(len(self.sent()), 1)

    def test_a_push_that_ran_but_whose_landing_check_could_not_start_may_have_been_sent(self):
        import subprocess
        refs, orders = desktop_commands.orders.refs, desktop_commands.orders

        def origin(args, timeout, env=None):
            if "ls-remote" in args:
                raise OSError(11, "Resource temporarily unavailable")              # the look cannot start
            return subprocess.CompletedProcess(args, 1, "", "connection reset")   # the push ran and exited 1
        peers, _origin_stubs = self.remote()
        lease = {"holder": "host", "holder_install": "i-host", "term": 2}
        with peers, patch.object(refs, "_origin", origin), patch.object(refs, "make_value", lambda root, d: "abc"), \
                patch.object(refs, "read", return_value=("l1", lease)), \
                patch.object(orders, "_install_of", return_value="i-peer"), \
                patch.object(orders, "read_orders", return_value=(None, {}, True)):
            with self.assertRaises(orders.MaybeSent):
                orders.post(self.ctx, "peer-a", "load", {})
            said = self.request("session stop Remote bug")
        self.assertIn("may have been sent", said)
        self.assertEqual(self.sent(), [("peer-a", "Remote bug", "stop")])

    def test_a_command_with_too_little_time_left_before_the_next_watch_is_not_sent(self):
        refs = desktop_commands.orders.refs
        peers, origin = self.remote()
        with peers, origin:
            self.ctx.watch_until = time.monotonic() + desktop_commands.orders.MIN_ORDER_S - 5
            self.assertIn("send it again in a minute", self.request("session stop Remote bug"))
            refs.read.assert_not_called()
            refs.write_orders.assert_not_called()

    def test_a_command_is_not_sent_when_the_other_machines_could_not_be_checked(self):
        self.observations.return_value = ([], [])
        with patch.object(desktop_commands.session_inventory, "peer_snapshots", return_value=([], True)), \
                patch.object(desktop_commands.orders, "post") as post:
            said = self.request("session stop Remote bug")
        self.assertIn("could not be checked", said)
        self.assertIn("no command was sent", said)
        post.assert_not_called()
        # Carrying out another machine's order, it says only what it can see here.
        with patch.object(desktop_commands.session_inventory, "peer_snapshots", return_value=([], True)):
            self.assertEqual(self.request("session stop Remote bug", forward=False),
                             "No open desktop session has that exact title on host.")

    def test_a_title_open_here_and_on_another_machine_is_refused_as_ambiguous(self):
        peers = [{"machine": "peer-a", "age_s": 5, "unavailable": [],
                  "sessions": [{"name": "My design", "provider": "tool", "state": "working", "source": "desktop"}]}]
        with patch.object(desktop_commands.session_inventory, "peer_snapshots", return_value=(peers, False)), \
                patch.object(desktop_commands.orders, "post") as post:
            for text in ("session stop My design", "session send My design\nGo on."):
                refusal = self.request(text)
                self.assertIn("multiple open sessions (on host, peer-a)", refusal)
                self.assertIn("No command was sent", refusal)
            post.assert_not_called()
        self.driver.desktop_control.assert_not_called()

    def test_a_long_title_is_found_on_another_machine_and_sent_exactly_as_typed(self):
        title = "Refactor the onboarding flow " * 6          # longer than a check-in keeps
        peers = [{"machine": "peer-a", "age_s": 5, "unavailable": [],
                  "sessions": [{"name": title.strip()[:120], "provider": "tool", "state": "working",
                                "source": "desktop"}]}]
        answered = {"id": "o1", "op": "desktop", "ok": True, "answer": {"ok": True, "reply": "Stopped."}}
        with patch.object(desktop_commands.session_inventory, "peer_snapshots", return_value=(peers, False)), \
                patch.object(desktop_commands.orders, "post", return_value={"ok": True, "id": "o1"}) as post, \
                patch.object(desktop_commands.orders, "wait_result", return_value=answered):
            self.observations.return_value = ([], [])
            self.assertEqual(self.request("session stop " + title.strip()), "peer-a: Stopped.")
            post.assert_called_once_with(self.ctx, "peer-a", "desktop", {"text": "session stop " + title.strip()})
            # An instruction too long to send is refused here.
            post.reset_mock()
            self.assertIn("longer than the 8 KB", self.request("session send %s\n%s" % (title.strip(), "x" * 9000)))
            post.assert_not_called()
        # On that machine, the full title it has matches what the owner typed, and so does the cut one.
        self.observations.return_value = ([("tool", self.driver, "desktop", dict(self.row, name=title.strip()))], [])
        for typed in (title.strip(), title.strip()[:120]):
            self.driver.desktop_control.reset_mock()
            self.request("session stop " + typed, forward=False)
            self.driver.desktop_control.assert_called_once()
