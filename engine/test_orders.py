"""Orders between machines: the machine running the manager posts, the other
machine's watcher carries them out.

The contract: what is on the orders and results refs is sealed with a key made
from the chat channel's secret, so it is ciphertext only, and a document that
does not open is never carried out or answered; a machine without the secret
neither posts nor serves; only the lease holder's own install posts, and only
to another machine that checked in, naming that machine's install; the watcher
refuses an order whose sender, install or term no longer match the lease, or
that is over 15 minutes old or dated over 5 minutes ahead, and leaves alone one
for another install under its name; each order runs at most once, even when the
watcher stops before taking it off the ref; at most 20 orders wait and 20
answers are kept, and a message over 8 KB is refused where it is posted; no
answer carries a local path, at any depth (a count under a path's name stays);
`remote` waits for the answer or says the order is queued; each stand-by pass
posts what waits there, and `remote ... pending --cached` reads it with no
order sent; the watch's own pass takes every order however short the watch,
within a budget of its own;
between passes the listener looks without the watch lock, retries a pass that
failed, leaves an order that comes near its deadline for the next pass, and
never runs an order, waits, or calls origin past the time the watch has left;
no call to origin for orders waits past its own time limit; a session command
never taken says the watcher there is not running.

Machines are clones of one bare origin (testkit.World); ZUUBA_TEST_NOW moves the clock.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import datetime as dt
import fcntl
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import context  # noqa: E402
import failover  # noqa: E402
import orders  # noqa: E402
import refs  # noqa: E402
import seal  # noqa: E402
import session_inventory  # noqa: E402
import testkit as k  # noqa: E402
from testkit import T0, World, git, plus  # noqa: E402

ORDERS, RESULTS = "refs/zuuba/orders/macb", "refs/zuuba/results/macb"
TOKEN = "123:abc"


def said(uuid, text):
    return {"type": "assistant", "uuid": uuid, "message": {"content": [{"type": "text", "text": text}]}}


def give_secret(box, token=TOKEN):
    """The chat channel's secret, as `zuuba up` saves it on each of the owner's machines."""
    os.makedirs(os.path.join(box.dir, "telegram"), exist_ok=True)
    with open(os.path.join(box.dir, "telegram", ".env"), "w") as fh:
        fh.write("TELEGRAM_BOT_TOKEN=%s\n" % token)


def project_key(token=TOKEN):
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, ".env"), "w") as fh:
            fh.write("TELEGRAM_BOT_TOKEN=%s\n" % token)
        return seal.project_key(context.load_driver("telegram", "chat_channel").shared_key(d), "demo")


def opened(w, ref, token=TOKEN):
    """What a ref holds, opened with the owner's key (None when the ref does not exist)."""
    doc = w.ref(ref)
    return None if doc is None else seal.unseal(project_key(token), ref, doc)


def pair(case, **changes):
    """maca runs the manager; macb stands by and has checked in. Both hold the chat channel's secret."""
    w = World(case, **changes)
    a, b = w.machine("maca"), w.machine("macb")
    give_secret(a)
    give_secret(b)
    a.at(T0)
    b.at(plus(1))
    return w, a, b


def order(w, b, oid, op, args, at, **changes):
    """An order as the lease holder posts it for macb, with `changes` made to it."""
    lease = w.lease()
    return dict({"id": oid, "op": op, "args": args, "from": lease["holder"], "install": lease["holder_install"],
                 "term": lease["term"], "at": at, "to": "macb", "to_install": b.state()["install_id"]}, **changes)


def put_doc(box, ref, doc):
    """Write a ref's document directly, compare-and-swap like any writer."""
    r = subprocess.run([sys.executable, "-c", "\n".join([
        "import json, sys; sys.path.insert(0, sys.argv[1]); import refs",
        "sha, _ = refs.read_swapped(sys.argv[2], sys.argv[3])",
        "assert refs.swap(sys.argv[2], sys.argv[3], sha, json.loads(sys.argv[4]))"]),
        k.ENGINE, box.repo, ref, json.dumps(doc)], env=box.env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def put_orders(box, rows, token=TOKEN):
    put_doc(box, ORDERS, seal.seal(project_key(token), ORDERS, {"orders": rows}))


def origin_sha(w, ref):
    return git(w.root, "--git-dir", w.origin, "rev-parse", ref)


def started(box, name):
    return [c for c in box.bg_calls() if c[c.index("--name") + 1] == name]


def watch_log(box):
    with open(os.path.join(box.home, "watch.log")) as fh:
        return [json.loads(line) for line in fh if line.strip()]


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

    def test_a_machine_without_the_chat_channel_secret_neither_posts_nor_serves(self):
        w, a, b = pair(self)
        os.remove(os.path.join(a.dir, "telegram", ".env"))
        blind = a.at(plus(2), "remote", "macb", "load", "--wait", "0")
        self.assertFalse(blind.json["ok"], blind)
        self.assertRegex(blind.json["error"], "chat channel's secret is missing on maca.*zuuba up there")
        self.assertIsNone(w.ref(ORDERS))
        give_secret(a)
        a.at(plus(2), "remote", "macb", "spawn", "demo-w-4-k", "--brief", a.brief(), "--wait", "0")
        os.remove(os.path.join(b.dir, "telegram", ".env"))
        sb = b.at(plus(3))
        self.assertEqual(sb.json["action"], "stand-by", sb)
        self.assertFalse(sb.json["orders"]["ok"])
        self.assertRegex(sb.json["orders"]["error"], "chat channel's secret is missing on macb")
        self.assertEqual(sb.json["pending_snapshot"], "no key")
        self.assertEqual(started(b, "demo-w-4-k"), [])
        self.assertEqual(len(opened(w, ORDERS)["orders"]), 1)                        # left for when it has one


class Sealed(unittest.TestCase):
    def test_what_crosses_is_ciphertext_and_opens_only_with_the_owners_key(self):
        w, a, b = pair(self)
        a.at(plus(2), "remote", "macb", "spawn", "demo-w-6-s", "--brief", a.brief(), "--wait", "0")
        b.set_sessions([k.session("mine-b1", sessionId="b1", status="idle", kind="interactive", cwd=b.repo)])
        b.transcript("b1", [said("k1", "Follow-ups: one.")])
        raw_orders = json.dumps(w.ref(ORDERS))
        self.assertEqual(sorted(w.ref(ORDERS)), ["sealed", "v"])
        for secret in ("do the thing", "demo-w-6-s", "maca", a.state()["install_id"]):
            self.assertNotIn(secret, raw_orders)
        self.assertEqual(opened(w, ORDERS)["orders"][0]["args"]["brief"], "do the thing\n")
        b.at(plus(3))
        raw_results = json.dumps(w.ref(RESULTS))
        for secret in ("Follow-ups", "spawned", "demo-w-6-s"):
            self.assertNotIn(secret, raw_results)
        self.assertEqual(opened(w, RESULTS)["pending"]["waiting"][0]["ask"]["text"], "Follow-ups: one.")
        with self.assertRaises(seal.Unopened):
            opened(w, RESULTS, token="999:other")                                   # another bot's secret
        with self.assertRaises(seal.Unopened):                                       # copied to another ref
            seal.unseal(project_key(), "refs/zuuba/results/macc", w.ref(RESULTS))

    def test_a_sealed_document_changed_on_the_way_does_not_open(self):
        key, ref = project_key(), ORDERS
        doc = seal.seal(key, ref, {"name": "aaaa"})
        raw = bytearray(__import__("base64").b64decode(doc["sealed"]))
        plain = json.dumps({"ref": ref, "data": {"name": "aaaa"}}, sort_keys=True)
        raw[seal.NONCE + plain.index("aaaa")] ^= 1                    # still valid text once decrypted: "`aaa"
        changed = dict(doc, sealed=__import__("base64").b64encode(bytes(raw)).decode("ascii"))
        with self.assertRaisesRegex(seal.Unopened, "changed"):
            seal.unseal(key, ref, changed)
        self.assertEqual(seal.unseal(key, ref, doc), {"name": "aaaa"})

    def test_a_forged_or_unsealed_order_is_never_carried_out_or_answered_and_is_logged_once(self):
        w, a, b = pair(self)
        forged = order(w, b, "oforged1", "spawn", {"name": "demo-w-9-f", "brief": "x"}, plus(2))
        for doc in ({"orders": [forged]},                                                    # plain text
                    seal.seal(project_key("999:other"), ORDERS, {"orders": [forged]})):     # another secret
            put_doc(a, ORDERS, doc)
            for when in (plus(3), plus(4)):
                sb = b.at(when)
                self.assertEqual(sb.json["orders"], {"ok": True, "taken": [], "unopened": True}, sb)
            self.assertEqual(started(b, "demo-w-9-f"), [])
            self.assertIsNone(find(opened(w, RESULTS), "oforged1"))
        logged = [e for e in watch_log(b) if e.get("unopened")]
        self.assertEqual([e["unopened"] for e in logged], [ORDERS, ORDERS])            # once for each document
        # The next real order replaces what did not open.
        oid = a.at(plus(5), "remote", "macb", "spawn", "demo-w-9-g", "--brief", a.brief(), "--wait", "0").json["id"]
        self.assertEqual([o["id"] for o in opened(w, ORDERS)["orders"]], [oid])
        b.at(plus(6))
        self.assertEqual(len(started(b, "demo-w-9-g")), 1)


def find(data, oid):
    return orders.find_result(data, oid)


class SSHDelivery(unittest.TestCase):
    def configured_pair(self, mode):
        world, sender, receiver = pair(self)
        with open(os.path.join(sender.home, "order-ssh.json"), "w") as fh:
            json.dump({"macb": "demo-ssh"}, fh)
        ssh = os.path.join(world.root, "ssh")
        with open(ssh, "w") as fh:
            fh.write("#!" + sys.executable + "\n" + "\n".join([
                "import os, subprocess, sys",
                f"mode = {mode!r}",
                'assert "-oStrictHostKeyChecking=yes" in sys.argv',
                'if mode == "host-key":',
                '    print("Host key verification failed.", file=sys.stderr)',
                '    sys.exit(255)',
                'if mode == "offline":',
                '    print("Connection refused", file=sys.stderr)',
                '    sys.exit(255)',
                f"env = {dict(receiver.env, ZUUBA_TEST_NOW=plus(2))!r}",
                f"args = {[sys.executable, k.ZUUBA, 'receive-order']!r}",
                f"reply = subprocess.run(args, cwd={receiver.repo!r}, env=env, capture_output=True, input=sys.stdin.buffer.read())",
                'if mode == "lost" and reply.returncode == 0:',
                '    print("Connection reset by peer", file=sys.stderr)',
                '    sys.exit(255)',
                "sys.stdout.buffer.write(reply.stdout)",
                "sys.stderr.buffer.write(reply.stderr)",
                "sys.exit(reply.returncode)",
            ]))
        os.chmod(ssh, 0o700)
        sender.env["PATH"] = world.root + os.pathsep + sender.env["PATH"]
        return world, sender, receiver

    def test_ssh_delivers_a_sealed_order_and_reply_without_posting_an_order_ref(self):
        world, sender, _ = self.configured_pair("direct")
        reply = sender.at(plus(2), "remote", "macb", "pending", "--wait", "0")
        self.assertTrue(reply.json["ok"], reply)
        self.assertEqual(reply.json["answer"]["waiting"], [])
        self.assertIsNone(world.ref(ORDERS))

    def test_cached_pending_marks_an_exchange_without_sending_its_text(self):
        question = {"worker": True, "ask": {"kind": "finished", "text": "ASK WORKER #3\nPrivate question"}}
        ordinary = {"worker": True, "ask": {"kind": "finished", "text": "DONE"}}
        snap = orders._snapshot_answer({"waiting": [question, ordinary]})
        self.assertTrue(snap["waiting"][0]["ask"]["worker_exchange"])
        self.assertNotIn("Private question", snap["waiting"][0]["ask"]["text"])
        self.assertEqual(snap["waiting"][1], ordinary)
        self.assertIn("Private question", question["ask"]["text"])

    def test_worker_exchange_stays_pending_until_ack_and_ssh_fetches_the_text(self):
        world, sender, receiver = self.configured_pair("direct")
        worker = "demo-w-7-x"
        session_id = "worker-session"
        question = "ASK WORKER #3\nWhere is the evidence?"
        receiver.set_sessions([k.session(worker, sessionId=session_id, status="idle", cwd=receiver.repo)])
        receiver.transcript(session_id, [said("question-key", question)])
        for _ in range(2):
            rows = receiver.at(plus(2), "pending").json["waiting"]
            self.assertEqual([row["ask"]["text"] for row in rows], [question])
        receiver.at(plus(3))
        snap = opened(world, RESULTS)["pending"]["waiting"]
        self.assertTrue(snap[0]["ask"]["worker_exchange"])
        self.assertNotIn(question, json.dumps(snap))
        reply = sender.at(plus(3), "remote", "macb", "pending", "--wait", "0")
        self.assertEqual(reply.json["answer"]["waiting"][0]["ask"]["text"], question)
        ack = sender.at(plus(3), "remote", "macb", "ack", session_id + "=question-key", "--wait", "0")
        self.assertTrue(ack.json["ok"], ack)
        self.assertEqual(receiver.at(plus(4), "pending").json["waiting"], [])
        self.assertIsNone(world.ref(ORDERS))

    def test_delivery_refuses_a_replaced_worker_session(self):
        world, sender, receiver = self.configured_pair("direct")
        worker = "demo-w-7-x"
        spawned = receiver.at(plus(2), "spawn", worker, "--brief", receiver.brief())
        self.assertTrue(spawned.json["ok"], spawned)
        reply = sender.at(plus(2), "remote", "macb", "resume-session", worker,
                          "--expect-session", "replaced-id", "--message", "question", "--wait", "0")
        self.assertFalse(reply.json["ok"], reply)
        self.assertIn("session changed", reply.json["answer"]["error"])
        self.assertEqual(len(started(receiver, worker)), 1)
        self.assertIsNone(world.ref(ORDERS))

    def test_offline_ssh_uses_sealed_git(self):
        world, sender, _ = self.configured_pair("offline")
        reply = sender.at(plus(2), "remote", "macb", "pending", "--wait", "0")
        self.assertTrue(reply.json["queued"], reply)
        self.assertEqual(opened(world, ORDERS)["orders"][0]["id"], reply.json["id"])

    def test_lost_ssh_reply_reuses_the_order_and_git_returns_its_original_result(self):
        world, sender, receiver = self.configured_pair("lost")
        queued = sender.at(plus(2), "remote", "macb", "pending", "--wait", "0")
        oid = queued.json["id"]
        self.assertEqual(opened(world, ORDERS)["orders"][0]["id"], oid)
        with open(os.path.join(receiver.home, "orders.json")) as fh:
            original = json.load(fh)["done"][oid]["result"]
        receiver.at(plus(3))
        self.assertEqual(find(opened(world, RESULTS), oid), original)

    def test_changed_host_key_rejects_delivery_without_git_fallback(self):
        world, sender, _ = self.configured_pair("host-key")
        reply = sender.at(plus(2), "remote", "macb", "pending", "--wait", "0")
        self.assertFalse(reply.json["ok"], reply)
        self.assertIn("Host key verification failed", reply.json["error"])
        self.assertIsNone(world.ref(ORDERS))


class CarryOut(unittest.TestCase):
    def test_a_spawn_runs_once_even_when_the_watcher_stops_before_taking_it_off_the_ref(self):
        w, a, b = pair(self)
        posted = a.at(plus(2), "remote", "macb", "spawn", "demo-w-7-x", "--brief", a.brief(), "--wait", "0")
        self.assertTrue(posted.json["queued"], posted)
        oid = posted.json["id"]
        waiting = opened(w, ORDERS)["orders"]
        self.assertEqual([(o["id"], o["op"], o["from"], o["term"], o["install"], o["to"], o["to_install"])
                          for o in waiting],
                         [(oid, "spawn", "maca", 1, a.state()["install_id"], "macb", b.state()["install_id"])])
        self.assertEqual(waiting[0]["args"]["brief"], "do the thing\n")
        with_order = origin_sha(w, ORDERS)

        sb = b.at(plus(3))
        self.assertEqual(sb.json["action"], "stand-by", sb)
        self.assertEqual(sb.json["orders"]["taken"], [{"id": oid, "op": "spawn", "ok": True}])
        self.assertIn("demo-w-7-x", b.names())
        self.assertEqual(opened(w, ORDERS)["orders"], [])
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
        self.assertEqual(opened(w, ORDERS)["orders"], [])
        # The refs keep no history.
        self.assertEqual(git(w.root, "--git-dir", w.origin, "rev-list", "--count", ORDERS), "1")
        self.assertEqual(git(w.root, "--git-dir", w.origin, "rev-list", "--count", RESULTS), "1")

    def test_a_remote_spawn_accepts_the_fix_job_kind(self):
        w, a, b = pair(self)
        posted = a.at(plus(2), "remote", "macb", "spawn", "demo-w-7-fix", "--brief", a.brief(),
                      "--job", "fix", "--wait", "0")
        self.assertTrue(posted.json["queued"], posted)
        oid = posted.json["id"]
        sb = b.at(plus(3))
        self.assertEqual(sb.json["orders"]["taken"], [{"id": oid, "op": "spawn", "ok": True}], sb)
        got = a.at(plus(3), "remote", "macb", "result", oid)
        self.assertTrue(got.json["ok"], got)
        self.assertTrue(got.json["answer"]["spawned"], got)
        self.assertEqual(got.json["answer"]["job"], "fix", got)
        self.assertIn("demo-w-7-fix", b.names())

    def test_a_watcher_stopped_while_carrying_an_order_out_never_runs_it_again(self):
        w, a, b = pair(self)
        oid = a.at(plus(2), "remote", "macb", "spawn", "demo-w-8-y", "--brief", a.brief(), "--wait", "0").json["id"]
        with open(os.path.join(b.home, "orders.json"), "w") as fh:     # it wrote the id down, then stopped
            json.dump({"done": {oid: {"at": plus(2), "result": None}}}, fh)
        sb = b.at(plus(3))
        self.assertEqual(sb.json["orders"]["taken"], [{"id": oid, "op": "spawn", "ok": False}], sb)
        self.assertEqual(started(b, "demo-w-8-y"), [])
        answer = opened(w, RESULTS)["results"][-1]["answer"]
        self.assertRegex(answer["error"], "macb stopped while carrying this out.*check before ordering it again")

    def test_stop_ack_and_a_session_command_run_through_the_engine_there(self):
        w, a, b = pair(self)
        b.set_sessions([k.session("demo-w-3-z", sessionId="z3", status="working")])
        stop = a.at(plus(2), "remote", "macb", "stop", "demo-w-3-z", "--wait", "0").json["id"]
        ack = a.at(plus(2), "remote", "macb", "ack", "b1=k1", "--wait", "0").json["id"]
        desk = a.at(plus(2), "remote", "macb", "desktop", "session", "stop", "Nothing", "here", "--wait", "0").json["id"]
        b.at(plus(3))
        self.assertEqual(b.names(), [])
        answers = {r["id"]: r for r in opened(w, RESULTS)["results"]}
        self.assertTrue(answers[stop]["answer"]["stopped"])
        self.assertEqual(answers[ack]["answer"]["acked"], 1)
        self.assertEqual(b.state("seen.json"), {"b1": "k1"})
        self.assertEqual(answers[desk]["answer"]["reply"], "No open desktop session has that exact title on macb.")

    def test_a_load_answer_carries_no_local_path_at_any_depth(self):
        w, a, b = pair(self)
        tree = os.path.join(b.repo, ".worktrees", "w1")
        b.set_sessions([k.session("demo-w-5-p", sessionId="p5", status="working", cwd=tree)])
        oid = a.at(plus(2), "remote", "macb", "load", "--wait", "0").json["id"]
        b.at(plus(3))
        answer = find(opened(w, RESULTS), oid)["answer"]
        self.assertEqual([wk["name"] for wk in answer["load"]["workers"]], ["demo-w-5-p"])
        self.assertNotIn("cwd", answer["load"]["workers"][0])
        self.assertEqual(answer["load"]["worktrees"], 0)                             # a count, not a path: kept
        self.assertNotIn(b.dir, json.dumps(opened(w, RESULTS)))
        # Text that names a path keeps only its last part.
        cut = orders.fit({"ok": False, "error": 'File "%s/engine/zuuba.py", line 3: see https://x.org/a/b' % b.dir},
                         orders.MAX_ANSWER)
        self.assertEqual(cut["error"], 'File ".../zuuba.py", line 3: see https://x.org/a/b')

    def test_a_watch_every_minute_takes_every_order_on_its_own_pass(self):
        w, a, b = pair(self, **{"machines.watch_minutes": 1})   # 20 s left to listen: less than an order is given
        oid = a.at(plus(2), "remote", "macb", "spawn", "demo-w-1-m", "--brief", a.brief(), "--wait", "0").json["id"]
        sb = b.at(plus(3))
        self.assertEqual(sb.json["orders"], {"ok": True, "taken": [{"id": oid, "op": "spawn", "ok": True}]}, sb)
        self.assertEqual(len(started(b, "demo-w-1-m")), 1)
        self.assertEqual(opened(w, ORDERS)["orders"], [])

    def test_an_order_dated_more_than_5_minutes_ahead_is_refused(self):
        now = orders.now_utc()
        lease = {"holder": "maca", "holder_install": "i-a", "term": 3}

        def dated(minutes):
            return {"id": "o1", "op": "load", "from": "maca", "install": "i-a", "term": 3,
                    "at": (now + dt.timedelta(minutes=minutes)).isoformat()}
        self.assertIsNone(orders.refusal(dated(4), lease, now))                     # two clocks a little apart
        self.assertRegex(orders.refusal(dated(6), lease, now), "taken within 15 min or not at all")
        self.assertIsNone(orders.refusal(dated(-14), lease, now))
        self.assertRegex(orders.refusal(dated(-16), lease, now), "taken within 15 min or not at all")

    def test_an_order_from_a_machine_that_no_longer_holds_the_lease_or_from_another_install_is_refused(self):
        w, a, b = pair(self)
        c = w.machine("macc")
        c.at(plus(1))
        a.at(plus(2), "remote", "macb", "spawn", "demo-w-1-a", "--brief", a.brief(), "--wait", "0")
        self.assertTrue(a.at(plus(3), "lease", "handoff", "--to", "macc").json["handed_off"])
        self.assertEqual(c.at(plus(4)).json["action"], "start+renew")                # term 2, macc's install
        forged = order(w, b, "oforged1", "spawn", {"name": "demo-w-1-b", "brief": "x"}, plus(4), install="not-macc")
        put_orders(a, opened(w, ORDERS)["orders"] + [forged])
        sb = b.at(plus(5))
        self.assertEqual(sb.json["action"], "stand-by", sb)
        refused = {r["id"]: r["refused"] for r in opened(w, RESULTS)["results"]}
        self.assertEqual(len(refused), 2, refused)
        self.assertRegex(refused.pop("oforged1"), "other than the one that holds the lease")
        self.assertRegex(list(refused.values())[0], r"came from maca \(term 1\).*macc does, term 2.*may send it again")
        self.assertEqual(b.bg_calls(), [])
        self.assertEqual(opened(w, ORDERS)["orders"], [])

    def test_an_order_for_another_install_under_this_name_is_left_for_it(self):
        w, a, b = pair(self)
        twin = order(w, b, "otwin1", "spawn", {"name": "demo-w-2-t", "brief": "x"}, plus(2), to_install="the-twin")
        put_orders(a, [twin])
        sb = b.at(plus(3))
        self.assertEqual(sb.json["orders"]["taken"], [], sb)
        self.assertEqual(started(b, "demo-w-2-t"), [])
        self.assertEqual([o["id"] for o in opened(w, ORDERS)["orders"]], ["otwin1"])   # not answered, not removed

    def test_an_order_not_taken_within_15_minutes_is_refused(self):
        w, a, b = pair(self)
        a.at(plus(2), "remote", "macb", "spawn", "demo-w-2-b", "--brief", a.brief(), "--wait", "0")
        a.at(plus(12))                                                               # the lease stays fresh
        sb = b.at(plus(18))
        self.assertEqual(sb.json["action"], "stand-by", sb)
        self.assertEqual([t["refused"] for t in sb.json["orders"]["taken"]], [True])
        self.assertRegex(opened(w, RESULTS)["results"][-1]["refused"], "taken within 15 min or not at all")
        self.assertEqual(started(b, "demo-w-2-b"), [])

    def test_twenty_orders_wait_at_most_and_twenty_answers_are_kept(self):
        w, a, b = pair(self)
        put_orders(a, [order(w, b, "obad%02d" % i, "stop", {"name": "not-a-worker"}, plus(2)) for i in range(20)])
        full = a.at(plus(2), "remote", "macb", "load", "--wait", "0")
        self.assertFalse(full.json["ok"], full)
        self.assertRegex(full.json["error"], "20 orders already wait on macb.*watcher is not running")
        b.at(plus(3))
        results = opened(w, RESULTS)["results"]
        self.assertEqual(len(results), 20)
        self.assertRegex(results[0]["answer"]["error"], "not one of this project's worker names")
        put_orders(a, [order(w, b, "onew%02d" % i, "stop", {"name": "not-a-worker"}, plus(4)) for i in range(5)])
        b.at(plus(5))
        ids = [r["id"] for r in opened(w, RESULTS)["results"]]
        self.assertEqual((len(ids), ids[0], ids[-5:]), (20, "obad05", ["onew%02d" % i for i in range(5)]))


class Remote(unittest.TestCase):
    def test_remote_waits_for_the_answer_and_otherwise_says_it_is_queued(self):
        w, a, b = pair(self)
        p = subprocess.Popen([sys.executable, k.ZUUBA, "remote", "macb", "pending", "--wait", "40"], cwd=a.repo,
                             env=dict(a.env, ZUUBA_TEST_NOW=plus(2)), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        deadline = time.monotonic() + 30
        while not (opened(w, ORDERS) or {}).get("orders") and time.monotonic() < deadline:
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
        self.assertEqual(opened(w, RESULTS)["pending"]["waiting"], [])


class Listening(unittest.TestCase):
    """Between passes, in-process: the listener and the loop that drives it."""

    def ctx(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        return SimpleNamespace(name="macb", checkout=home.name, path=lambda *p: os.path.join(home.name, *p))

    def test_the_listener_serves_what_waits_from_the_start_and_retries_a_pass_that_failed(self):
        ctx = self.ctx()
        with patch.object(orders, "LISTEN_S", 0), patch.object(orders.refs, "peek", return_value="s1") as peek, \
                patch.object(orders, "service", side_effect=[{"ok": False}, {"ok": True}, {"ok": True}]) as serve:
            listener = orders.Listener(ctx)
            self.assertEqual(listener.moved(), "s1")         # posted just after the watch's own pass: still taken
            listener.serve("s1")                                # that pass failed...
            self.assertEqual(listener.moved(), "s1")         # ...so the next look tries again
            listener.serve("s1")
            self.assertIsNone(listener.moved())               # served: nothing moved since
            peek.return_value = "s2"
            self.assertEqual(listener.moved(), "s2")
            peek.side_effect = RuntimeError("cannot reach origin")
            self.assertIsNone(listener.moved())               # never raises
        self.assertEqual(serve.call_count, 2)

    def test_the_loop_looks_without_the_watch_lock_serves_with_it_and_stops_before_the_deadline(self):
        ctx = self.ctx()
        seen = []

        def lock_is_free():
            fh = open(ctx.path("watch.lock"), "w")
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except OSError:
                return False
            finally:
                fh.close()

        class Stub:
            def moved(self):
                seen.append(("look", lock_is_free()))
                return "s1" if len(seen) == 1 else None

            def serve(self, sha):
                seen.append(("serve", lock_is_free()))

        with patch.object(orders, "LISTEN_S", 0.05), patch.object(orders, "MIN_ORDER_S", 0.3):
            start = time.monotonic()
            failover.listen_for_orders(ctx, start + 0.8, Stub())
            self.assertLess(time.monotonic(), start + 0.8 - 0.2)   # it stopped with time left to finish an order
        self.assertEqual(seen[:2], [("look", True), ("serve", False)])
        self.assertTrue(all(free for what, free in seen if what == "look"))

    def test_nothing_runs_or_waits_past_the_time_the_watch_has_left(self):
        ctx = SimpleNamespace(name="macb", checkout="/nowhere", home="/nowhere", watch_until=time.monotonic() + 3)
        with patch.object(orders, "key", return_value=b"k" * 32), patch.object(orders.refs, "peek") as peek:
            start = time.monotonic()
            self.assertIsNone(orders.wait_result(ctx, "macb", "o1", 45))
            self.assertLess(time.monotonic() - start, 1)
            peek.assert_not_called()
        ctx.watch_until = time.monotonic() + 60
        with patch.object(orders.subprocess, "run", side_effect=orders.subprocess.TimeoutExpired("zuuba", 1)) as run:
            self.assertRegex(orders._engine(ctx, "load")["error"], "no answer within")
            self.assertLessEqual(run.call_args.kwargs["timeout"], 55)

    def test_whatever_goes_wrong_carrying_an_order_out_is_its_answer(self):
        ctx = SimpleNamespace(name="macb")
        with patch.object(orders, "execute", side_effect=TypeError("boom")):
            self.assertEqual(orders._execute(ctx, {"op": "spawn"}), {"ok": False, "error": "spawn failed on macb: boom"})
        # And whatever goes wrong in the rest of a pass is the pass's answer, never the end of the watch.
        with patch.object(orders, "_service", side_effect=KeyError("/Users/someone/repo/engine/orders.py")):
            self.assertEqual(orders.service(ctx), {"ok": False, "error": "'.../orders.py'"})

    def test_the_watch_pass_takes_every_order_and_only_the_listen_loop_leaves_one_near_its_deadline(self):
        ctx = self.ctx()
        ctx.__dict__.update(home=ctx.checkout, stale_s=900, profile={"machines": {"watch_minutes": 1}},
                            answer=lambda r: r, state=lambda: {"install_id": "i-b"})
        lease = {"holder": "maca", "holder_install": "i-a", "term": 3}

        def posted(oid):
            return ("s-" + oid, {"orders": [{"id": oid, "op": "load", "args": {}, "from": "maca", "install": "i-a",
                                             "term": 3, "at": orders.now_utc().isoformat(), "to": "macb",
                                             "to_install": "i-b"}]}, True)
        ran, passes = [], {}

        def watch_once(ctx, dry_run=False):
            passes["watch"] = orders.service(ctx, lease)
            return {"ok": True, "action": "stand-by"}

        def listen(ctx, deadline, listener):
            passes["listen"] = listener.serve("s-o2")
            passes["seen"] = listener.sha
        with patch.object(orders, "key", return_value=b"k" * 32), \
                patch.object(orders, "read_orders", side_effect=[posted("o1"), posted("o2")]), \
                patch.object(orders.refs, "read", return_value=("l1", lease)), \
                patch.object(orders, "_execute", side_effect=lambda c, o: ran.append(o["id"]) or {"ok": True}), \
                patch.object(orders, "_publish", return_value=True), patch.object(orders, "_remove", return_value=True), \
                patch.object(failover, "watch_once", side_effect=watch_once), patch.object(failover, "out"), \
                patch.object(failover.delegate, "has_open_escalations", return_value=False), \
                patch.object(failover, "listen_for_orders", side_effect=listen):
            failover.cmd_watch(ctx, SimpleNamespace(dry_run=False, listen=True))
        # A watch every minute leaves 20 s to listen, less than an order is given: its own pass still takes it.
        self.assertEqual(ran, ["o1"])
        self.assertEqual(passes["watch"], {"ok": True, "taken": [{"id": "o1", "op": "load", "ok": True}]})
        self.assertEqual(passes["listen"], {"ok": True, "taken": [], "deferred": True})   # left for the next pass
        self.assertIsNone(passes["seen"])                                                   # and looked at again

    def test_between_passes_every_call_to_origin_is_held_to_the_time_left(self):
        ctx = self.ctx()
        ctx.__dict__.update(stale_s=900, state=lambda: {"install_id": "i-b"}, watch_until=time.monotonic() + 40)
        key = b"k" * 32
        lease = {"holder": "macb", "holder_install": "i-b", "term": 3}
        theirs = {"id": "o1", "op": "load", "args": {}, "from": "macb", "install": "i-b", "term": 3,
                  "at": orders.now_utc().isoformat(), "to": "macb", "to_install": "i-b"}
        given = []

        def took(name, answer):
            def call(*args):
                given.append((name, args[-1]))
                return answer
            return call
        with patch.object(orders, "key", return_value=key), patch.object(orders, "LISTEN_S", 0), \
                patch.object(orders, "_execute", return_value={"ok": True}), \
                patch.multiple(orders.refs, peek=took("peek", "s1"), read=took("read", ("l1", lease)),
                               read_orders=took("read_orders", ("s1", seal.seal(key, ORDERS, {"orders": [theirs]}))),
                               read_results=took("read_results", (None, None)),
                               write_orders=took("write_orders", True), write_results=took("write_results", True),
                               fetch_checkins=took("fetch_checkins", [{"host": "macc", "install_id": "i-c",
                                                                       "at": orders.now_utc().isoformat()}])):
            self.assertEqual(orders.service(ctx)["taken"], [{"id": "o1", "op": "load", "ok": True}])
            self.assertTrue(orders.post(ctx, "macc", "load", {})["ok"])
            self.assertIsNone(orders.wait_result(ctx, "macc", "o9", 0.3))
            orders.Listener(ctx).moved()
            given[:] = [g for g in given if g[0] != "fetch_checkins"]
            session_inventory.peer_snapshots(ctx)   # what a session command reads first
            self.assertIn("fetch_checkins", {name for name, _ in given})
        self.assertEqual({name for name, _ in given}, {"peek", "read", "read_orders", "read_results", "write_orders",
                                                       "write_results", "fetch_checkins"})
        for name, timeout in given:
            self.assertIsInstance(timeout, int, name)
            self.assertLessEqual(timeout, 35, name)
        ctx.watch_until = None                     # a command run by hand: each call's own limit, no deadline
        self.assertEqual((orders._net(ctx), orders._net(ctx, refs.PEEK_TIMEOUT_S)),
                         (refs.NET_TIMEOUT_S, refs.PEEK_TIMEOUT_S))

    def test_a_session_command_never_taken_says_the_watcher_there_is_not_running(self):
        ctx = self.ctx()
        now = orders.now_utc()

        def sent_ago(minutes, action, title):
            return {"machine": "macb", "title": title, "action": action,
                    "at": (now - dt.timedelta(minutes=minutes)).isoformat()}
        orders._private_write(ctx.path("orders-sent.json"), {
            "owait1": sent_ago(21, "stop", "Fix login"),     # still waiting on its ref
            "ogone1": sent_ago(21, "send", "Ship it"),       # off the ref, with no answer
            "onew1": sent_ago(2, "send", "Too soon")})       # still waiting, and young
        with patch.object(orders, "key", return_value=b"k" * 32), \
                patch.object(orders, "read_results", return_value=("r1", {"results": []}, True)), \
                patch.object(orders, "read_orders", return_value=("s1", {"orders": [{"id": "owait1"}, {"id": "onew1"}]},
                                                                  True)):
            lines = orders.confirmed_controls(ctx)
        self.assertEqual(sorted(lines), [
            'macb has not taken it: its watcher is not running, so your stop for "Fix login" was not done there.',
            'macb never answered your send for "Ship it": no answer was found, so check that session there.'])
        with open(ctx.path("orders-sent.json")) as fh:
            self.assertEqual(list(json.load(fh)), ["onew1"])                         # each said once

    def test_a_session_command_whose_answers_could_not_be_read_is_kept_however_old(self):
        ctx = self.ctx()
        old = {"machine": "macb", "title": "Ship it", "action": "send",
               "at": (orders.now_utc() - dt.timedelta(minutes=30)).isoformat()}
        orders._private_write(ctx.path("orders-sent.json"), {"oold1": old})
        with patch.object(orders, "key", return_value=b"k" * 32), \
                patch.object(orders, "read_results", side_effect=RuntimeError("cannot reach origin")):
            self.assertEqual(orders.confirmed_controls(ctx), [])
        with open(ctx.path("orders-sent.json")) as fh:
            self.assertEqual(list(json.load(fh)), ["oold1"])                         # said once it can be read

    def test_a_watch_pass_has_a_budget_of_its_own_within_the_takeover_time(self):
        seen = []

        def watch_once(ctx, dry_run=False):
            seen.append(orders.time_left(ctx))
            return {"ok": True, "action": "renew"}
        # Half the takeover time; less when that would bring the holder's next renewal near it.
        for watch_min, takeover_min, budget in ((5, 15, 450), (5, 10, 285), (1, 2, 45)):
            ctx = self.ctx()
            ctx.__dict__.update(stale_s=takeover_min * 60, profile={"machines": {"watch_minutes": watch_min}},
                                answer=lambda r: r)
            with patch.object(failover, "watch_once", side_effect=watch_once), patch.object(failover, "out"), \
                    patch.object(failover.delegate, "has_open_escalations", return_value=False):
                failover.cmd_watch(ctx, SimpleNamespace(dry_run=False, listen=False))
            self.assertIsNotNone(seen[-1], (watch_min, takeover_min))
            self.assertAlmostEqual(seen[-1], budget, delta=2)
        self.assertGreater(45, orders.MIN_ORDER_S)   # the shortest budget still takes an order

    def test_a_restart_or_a_rename_runs_its_pass_within_the_same_budget(self):
        ctx = self.ctx()
        ctx.__dict__.update(stale_s=900, manager="zuuba-demo", name="macb", slug="demo", answer=lambda r: r,
                            state=lambda: {"install_id": "i-b"}, ai=SimpleNamespace(sessions=lambda: []),
                            relay=lambda name=None: "zuuba-relay-%s" % (name or "macb"),
                            profile={"machines": {"watch_minutes": 5, "in_charge": "maca",
                                                  "list": [{"name": n} for n in ("maca", "macb", "macc")]}})
        seen = []

        def watch_once(ctx, dry_run=False):
            seen.append(orders.time_left(ctx))
            return {"ok": True, "action": "stand-by", "holder": "maca"}
        with patch.dict(os.environ, {"ZUUBA_SID_TRIES": "1"}), patch.object(failover, "watch_once", side_effect=watch_once), \
                patch.object(failover.refs, "read", return_value=("l1", {"holder": "maca"})), \
                patch.object(failover, "out"):
            failover.restart(ctx)
            ctx.watch_until = None                 # each run is its own process
            failover.cmd_rename(ctx, SimpleNamespace(name="macc"))
        self.assertEqual(len(seen), 2)
        for left in seen:
            self.assertIsNotNone(left)
            self.assertAlmostEqual(left, 450, delta=2)

    def test_a_message_or_session_command_over_8_kb_is_refused_where_it_is_posted(self):
        ctx, cap = SimpleNamespace(slug="demo"), orders.MAX_TEXT
        for op, words, message in (("resume", ["demo-w-1-x"], "x" * (cap + 1)),
                                   ("desktop", ["session", "send", "Ship it", "x" * cap], None)):
            with patch("sys.stdout", new_callable=io.StringIO) as said, self.assertRaises(SystemExit) as stopped:
                orders._cli_args(ctx, SimpleNamespace(op=op, args=words, message=message))
            self.assertEqual(stopped.exception.code, 2, op)
            self.assertRegex(said.getvalue(), "longer than the 8 KB one order may carry")
        at_cap = orders._cli_args(ctx, SimpleNamespace(op="resume", args=["demo-w-1-x"], message="x" * cap))
        self.assertEqual(len(at_cap["message"]), cap)

    def test_posting_what_waits_keeps_the_orders_the_book_took_meanwhile(self):
        ctx = self.ctx()

        def meanwhile(*args, **kwargs):
            orders._save_book(ctx, {"done": {"o1": {"at": orders.now_utc().isoformat(), "result": None}}})
            return True
        with patch.object(orders, "key", return_value=b"k" * 32), \
                patch.object(orders, "_engine", return_value={"ok": True, "waiting": []}), \
                patch.object(orders, "_publish", side_effect=meanwhile):
            self.assertEqual(orders.publish_pending(ctx), "posted")
        book = orders._book(ctx)
        self.assertEqual((list(book["done"]), bool(book["pending_digest"])), (["o1"], True))


class Origin(unittest.TestCase):
    def test_no_call_to_origin_for_orders_waits_past_its_time(self):
        w = World(self)
        a = w.machine("maca", install=False)
        self.assertTrue(refs.swap(a.repo, ORDERS, None, {"x": 1}))
        self.assertTrue(refs.write(a.repo, refs.LEASE, None, {"holder": "maca"}))
        sha = refs.peek(a.repo, ORDERS)
        stub = k.tmp(self, "zuuba-git-")
        k.write_stub(os.path.join(stub, "git"), "\n".join([
            "#!/bin/sh",   # hangs on the git commands named in STUB_HANG, like an origin that never answers,
            'for a in "$@"; do case " $STUB_HANG " in *" $a "*) exec sleep 10;; esac; done',
            'for a in "$@"; do case " $STUB_FAIL " in *" $a "*) exit 1;; esac; done',   # and fails those in STUB_FAIL
            'exec "%s" "$@"' % shutil.which("git"), ""]))
        with_stub = dict(PATH=stub + os.pathsep + os.environ["PATH"], STUB_HANG="", STUB_FAIL="")
        for hang, call in (("ls-remote", lambda: refs.peek(a.repo, ORDERS, 1)),
                           ("ls-remote", lambda: refs.read(a.repo, refs.LEASE, 1)),
                           ("fetch", lambda: refs.read(a.repo, refs.LEASE, 1)),
                           ("ls-remote", lambda: refs.read_swapped(a.repo, ORDERS, 1)),   # its own look first
                           ("fetch", lambda: refs.read_swapped(a.repo, ORDERS, 1)),
                           ("push", lambda: refs.swap(a.repo, ORDERS, sha, {"x": 2}, 1)),
                           ("push ls-remote", lambda: refs.swap(a.repo, ORDERS, sha, {"x": 2}, 1))):   # and its check
            with patch.dict(os.environ, with_stub, STUB_HANG=hang):
                start = time.monotonic()
                with self.assertRaisesRegex(RuntimeError, "no answer within 1 s"):
                    call()
                self.assertLess(time.monotonic() - start, 5, hang)
        # A push with no answer, or one that failed when origin then could not be asked, may still land.
        for hang, failing in (("push", ""), ("ls-remote", "push")):
            with patch.dict(os.environ, with_stub, STUB_HANG=hang, STUB_FAIL=failing):
                with self.assertRaises(refs.Unconfirmed):
                    refs.swap(a.repo, ORDERS, sha, {"x": 2}, 1)
        with patch.dict(os.environ, with_stub, STUB_FAIL="push"):   # origin answers: the ref did not move
            self.assertFalse(refs.swap(a.repo, ORDERS, sha, {"x": 2}, 1))
        self.assertEqual(w.ref(ORDERS), {"x": 1})


if __name__ == "__main__":
    unittest.main()
