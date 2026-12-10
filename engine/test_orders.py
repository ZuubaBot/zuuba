"""Orders between machines: the machine running the manager posts, the other
machine's watcher carries them out.

The contract: only the lease holder's own install posts, and only to another
machine that checked in; the watcher refuses an order whose sender, install or
term no longer match the lease, or that is over 15 minutes old; each order runs
at most once, even when the watcher stops before taking it off the ref; at most
20 orders wait and 20 answers are kept; `remote` waits for the answer or says
the order is queued; each stand-by pass posts what waits there, without a local
path, and `remote ... pending --cached` reads it with no order sent.

Machines are clones of one bare origin (testkit.World); ZUUBA_TEST_NOW moves the clock.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import json
import os
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as k  # noqa: E402
from testkit import T0, World, git, plus  # noqa: E402

ORDERS, RESULTS = "refs/zuuba/orders/macb", "refs/zuuba/results/macb"


def said(uuid, text):
    return {"type": "assistant", "uuid": uuid, "message": {"content": [{"type": "text", "text": text}]}}


def pair(case, **changes):
    """maca runs the manager; macb stands by and has checked in."""
    w = World(case, **changes)
    a, b = w.machine("maca"), w.machine("macb")
    a.at(T0)
    b.at(plus(1))
    return w, a, b


def order(w, oid, op, args, at, **changes):
    """An order as the lease holder posts it, with `changes` made to it."""
    lease = w.lease()
    return dict({"id": oid, "op": op, "args": args, "from": lease["holder"], "install": lease["holder_install"],
                 "term": lease["term"], "at": at}, **changes)


def put_orders(box, rows):
    """Write macb's orders ref directly, compare-and-swap like any writer."""
    r = subprocess.run([sys.executable, "-c", "\n".join([
        "import json, sys; sys.path.insert(0, sys.argv[1]); import refs",
        "sha, _ = refs.read_orders(sys.argv[2], 'macb')",
        "assert refs.write_orders(sys.argv[2], 'macb', sha, json.loads(sys.argv[3]))"]),
        k.ENGINE, box.repo, json.dumps({"orders": rows})], env=box.env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def origin_sha(w, ref):
    return git(w.root, "--git-dir", w.origin, "rev-parse", ref)


def started(box, name):
    return [c for c in box.bg_calls() if c[c.index("--name") + 1] == name]


class Post(unittest.TestCase):
    def test_only_the_lease_holder_posts_and_only_to_another_machine_that_checked_in(self):
        w, a, b = pair(self)
        by_standby = b.at(plus(2), "remote", "maca", "load", "--wait", "0")
        self.assertFalse(by_standby.json["ok"], by_standby)
        self.assertRegex(by_standby.json["error"], "only the machine running Zuuba.*macb does not.*with maca")
        self.assertIsNone(w.ref("refs/zuuba/orders/maca"))
        self.assertEqual(a.at(plus(2), "remote", "maca", "load").status, 2)          # itself
        absent = a.at(plus(2), "remote", "macc", "load", "--wait", "0")
        self.assertFalse(absent.json["ok"], absent)
        self.assertRegex(absent.json["error"], "macc has not checked in within 15 min.*Machines that have: macb")
        self.assertIsNone(w.ref("refs/zuuba/orders/macc"))


class CarryOut(unittest.TestCase):
    def test_a_spawn_runs_once_even_when_the_watcher_stops_before_taking_it_off_the_ref(self):
        w, a, b = pair(self)
        posted = a.at(plus(2), "remote", "macb", "spawn", "demo-w-7-x", "--brief", a.brief(), "--wait", "0")
        self.assertTrue(posted.json["queued"], posted)
        oid = posted.json["id"]
        waiting = w.ref(ORDERS)["orders"]
        self.assertEqual([(o["id"], o["op"], o["from"], o["term"], o["install"]) for o in waiting],
                         [(oid, "spawn", "maca", 1, a.state()["install_id"])])
        self.assertEqual(waiting[0]["args"]["brief"], "do the thing\n")
        with_order = origin_sha(w, ORDERS)

        sb = b.at(plus(3))
        self.assertEqual(sb.json["action"], "stand-by", sb)
        self.assertEqual(sb.json["orders"]["taken"], [{"id": oid, "op": "spawn", "ok": True}])
        self.assertIn("demo-w-7-x", b.names())
        self.assertEqual(w.ref(ORDERS)["orders"], [])
        got = a.at(plus(3), "remote", "macb", "result", oid)
        self.assertTrue(got.json["ok"], got)
        self.assertTrue(got.json["answer"]["spawned"])
        self.assertNotIn("brief", got.json["answer"])                                # no local path crosses
        with open(os.path.join(b.home, "briefs", "demo-w-7-x.md")) as fh:
            self.assertEqual(fh.read(), "do the thing\n")
        self.assertEqual([n for n in os.listdir(os.path.join(b.home, "briefs")) if n.startswith("order-")], [])

        # As if the watcher had stopped after running it, before taking it off the ref.
        git(w.root, "--git-dir", w.origin, "update-ref", ORDERS, with_order)
        again = b.at(plus(4))
        self.assertEqual(again.json["orders"]["taken"], [{"id": oid, "op": "spawn", "ok": True}])
        self.assertEqual(len(started(b, "demo-w-7-x")), 1)                           # never twice
        self.assertEqual(w.ref(ORDERS)["orders"], [])
        # The refs keep no history: a brief taken off the list is gone from what anyone can fetch.
        self.assertEqual(git(w.root, "--git-dir", w.origin, "rev-list", "--count", ORDERS), "1")
        self.assertEqual(git(w.root, "--git-dir", w.origin, "rev-list", "--count", RESULTS), "1")

    def test_a_watcher_stopped_while_carrying_an_order_out_never_runs_it_again(self):
        w, a, b = pair(self)
        oid = a.at(plus(2), "remote", "macb", "spawn", "demo-w-8-y", "--brief", a.brief(), "--wait", "0").json["id"]
        with open(os.path.join(b.home, "orders.json"), "w") as fh:     # it wrote the id down, then stopped
            json.dump({"done": {oid: {"at": plus(2), "result": None}}}, fh)
        sb = b.at(plus(3))
        self.assertEqual(sb.json["orders"]["taken"], [{"id": oid, "op": "spawn", "ok": False}], sb)
        self.assertEqual(started(b, "demo-w-8-y"), [])
        answer = w.ref(RESULTS)["results"][-1]["answer"]
        self.assertRegex(answer["error"], "macb stopped while carrying this out.*check before ordering it again")

    def test_stop_ack_and_a_session_command_run_through_the_engine_there(self):
        w, a, b = pair(self)
        b.set_sessions([k.session("demo-w-3-z", sessionId="z3", status="working")])
        stop = a.at(plus(2), "remote", "macb", "stop", "demo-w-3-z", "--wait", "0").json["id"]
        ack = a.at(plus(2), "remote", "macb", "ack", "b1=k1", "--wait", "0").json["id"]
        desk = a.at(plus(2), "remote", "macb", "desktop", "session", "stop", "Nothing", "here", "--wait", "0").json["id"]
        b.at(plus(3))
        self.assertEqual(b.names(), [])
        answers = {r["id"]: r for r in w.ref(RESULTS)["results"]}
        self.assertTrue(answers[stop]["answer"]["stopped"])
        self.assertEqual(answers[ack]["answer"]["acked"], 1)
        self.assertEqual(b.state("seen.json"), {"b1": "k1"})
        self.assertEqual(answers[desk]["answer"]["reply"], "No open desktop session has that exact title on macb.")

    def test_an_order_from_a_machine_that_no_longer_holds_the_lease_or_from_another_install_is_refused(self):
        w, a, b = pair(self)
        c = w.machine("macc")
        c.at(plus(1))
        a.at(plus(2), "remote", "macb", "spawn", "demo-w-1-a", "--brief", a.brief(), "--wait", "0")
        self.assertTrue(a.at(plus(3), "lease", "handoff", "--to", "macc").json["handed_off"])
        self.assertEqual(c.at(plus(4)).json["action"], "start+renew")                # term 2, macc's install
        forged = order(w, "oforged1", "spawn", {"name": "demo-w-1-b", "brief": "x"}, plus(4), install="not-macc")
        put_orders(a, w.ref(ORDERS)["orders"] + [forged])
        sb = b.at(plus(5))
        self.assertEqual(sb.json["action"], "stand-by", sb)
        refused = {r["id"]: r["refused"] for r in w.ref(RESULTS)["results"]}
        self.assertEqual(len(refused), 2, refused)
        self.assertRegex(refused.pop("oforged1"), "another install|other than the one that holds the lease")
        self.assertRegex(list(refused.values())[0], r"came from maca \(term 1\).*macc does, term 2")
        self.assertEqual(b.bg_calls(), [])
        self.assertEqual(w.ref(ORDERS)["orders"], [])

    def test_an_order_not_taken_within_15_minutes_is_refused(self):
        w, a, b = pair(self)
        a.at(plus(2), "remote", "macb", "spawn", "demo-w-2-b", "--brief", a.brief(), "--wait", "0")
        a.at(plus(12))                                                               # the lease stays fresh
        sb = b.at(plus(18))
        self.assertEqual(sb.json["action"], "stand-by", sb)
        self.assertEqual([t["refused"] for t in sb.json["orders"]["taken"]], [True])
        self.assertRegex(w.ref(RESULTS)["results"][-1]["refused"], "taken within 15 min or not at all")
        self.assertEqual(started(b, "demo-w-2-b"), [])

    def test_twenty_orders_wait_at_most_and_twenty_answers_are_kept(self):
        w, a, b = pair(self)
        put_orders(a, [order(w, "obad%02d" % i, "stop", {"name": "not-a-worker"}, plus(2)) for i in range(20)])
        full = a.at(plus(2), "remote", "macb", "load", "--wait", "0")
        self.assertFalse(full.json["ok"], full)
        self.assertRegex(full.json["error"], "20 orders already wait on macb.*watcher is not running")
        b.at(plus(3))
        results = w.ref(RESULTS)["results"]
        self.assertEqual(len(results), 20)
        self.assertRegex(results[0]["answer"]["error"], "not one of this project's worker names")
        put_orders(a, [order(w, "onew%02d" % i, "stop", {"name": "not-a-worker"}, plus(4)) for i in range(5)])
        b.at(plus(5))
        ids = [r["id"] for r in w.ref(RESULTS)["results"]]
        self.assertEqual((len(ids), ids[0], ids[-5:]), (20, "obad05", ["onew%02d" % i for i in range(5)]))


class Remote(unittest.TestCase):
    def test_remote_waits_for_the_answer_and_otherwise_says_it_is_queued(self):
        w, a, b = pair(self)
        p = subprocess.Popen([sys.executable, k.ZUUBA, "remote", "macb", "pending", "--wait", "40"], cwd=a.repo,
                             env=dict(a.env, ZUUBA_TEST_NOW=plus(2)), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        deadline = time.monotonic() + 30
        while not (w.ref(ORDERS) or {}).get("orders") and time.monotonic() < deadline:
            time.sleep(0.2)
        b.at(plus(2))
        out, err = p.communicate(timeout=60)
        got = json.loads(out)
        self.assertEqual((got["ok"], got["machine"], got["op"], got["answer"]["waiting"]), (True, "macb", "pending", []),
                         err)
        queued = a.at(plus(3), "remote", "macb", "load", "--wait", "0")
        self.assertEqual((queued.json["ok"], queued.json["queued"]), (True, True), queued)
        self.assertRegex(queued.json["note"], "zuuba remote macb result %s" % queued.json["id"])
        missing = a.at(plus(3), "remote", "macb", "result", "onever1")
        self.assertFalse(missing.json["ok"])

    def test_each_stand_by_pass_posts_what_waits_there_and_remote_reads_it_with_no_order(self):
        w, a, b = pair(self)
        empty = a.at(plus(2), "remote", "macb", "pending", "--cached")
        self.assertEqual((empty.json["cached"], empty.json["waiting"]), (True, []), empty)
        self.assertEqual(empty.json["at"][:4], "2026")
        self.assertIsInstance(empty.json["checked_in_s"], int)
        b.set_sessions([k.session("mine-b1", sessionId="b1", status="idle", kind="interactive", cwd=b.repo)])
        b.transcript("b1", [said("k1", "Follow-ups: one.")])
        self.assertEqual(b.at(plus(3)).json["pending_snapshot"], "posted")
        self.assertEqual(b.at(plus(4)).json["pending_snapshot"], "unchanged")
        got = a.at(plus(4), "remote", "macb", "pending", "--cached")
        rows = got.json["waiting"]
        self.assertEqual([(r["session_id"], r["key"], r["ask"]["text"]) for r in rows], [("b1", "k1", "Follow-ups: one.")])
        self.assertNotIn("cwd", rows[0])                                             # no local path crosses
        self.assertIsNone(w.ref(ORDERS))                                             # no order was sent
        a.at(plus(5), "remote", "macb", "ack", "b1=k1", "--wait", "0")
        b.at(plus(6))
        self.assertEqual(w.ref(RESULTS)["pending"]["waiting"], [])


if __name__ == "__main__":
    unittest.main()
