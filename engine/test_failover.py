"""Failover: exactly one machine runs the manager.

The contract: the lease on origin moves only by compare-and-swap (a stale
write is refused); the machine the profile puts in charge takes an absent
lease, no other machine does; the holder renews and restarts a dead manager;
every other machine stands by with no session (its watcher carries out the
manager's orders, test_orders.py) and takes over only once the lease has gone
stale for the profile's takeover time, letting the owner alone through on the
chat channel and telling them; a machine that finds the lease elsewhere stops
its own manager; an unreachable origin changes nothing; pause stops the manager
everywhere; only the holder hands off; one watch runs at a time per machine.

Machines are clones of one bare origin, each with its own stand-in AI tool and
state folder (testkit.World); ZUUBA_TEST_NOW moves the clock.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as k  # noqa: E402
from testkit import T0, World, git, plus, stamp  # noqa: E402

MANAGER = "zuuba-demo"
RELAY_A, RELAY_B = "zuuba-demo-relay-maca", "zuuba-demo-relay-macb"


def lock_holder(case, box):
    """Hold the machine's watch lock from another process until the test ends."""
    p = subprocess.Popen([sys.executable, "-c", "\n".join([
        "import fcntl, sys, time",
        "f = open(sys.argv[1], 'w'); fcntl.flock(f, fcntl.LOCK_EX)",
        "print('held', flush=True); time.sleep(20)"]), os.path.join(box.home, "watch.lock")],
        stdout=subprocess.PIPE, text=True)

    def stop():
        p.kill()
        p.wait()
        p.stdout.close()
    case.addCleanup(stop)
    case.assertEqual(p.stdout.readline().strip(), "held")
    return stop


def access(box, data=None):
    path = os.path.join(box.dir, "telegram", "access.json")
    if data is not None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            json.dump(data, fh)
    with open(path) as fh:
        return json.load(fh)


def manager_starts(box):
    return [c for c in box.calls() if "--bg" in c and "/zuuba run" in c]


class Watch(unittest.TestCase):
    def test_the_machine_in_charge_takes_an_absent_lease_and_starts_the_manager_the_others_wait(self):
        w = World(self)
        b = w.machine("macb")
        self.assertEqual(b.at(T0).json["action"], "wait")
        self.assertIsNone(w.lease())
        self.assertFalse(b.started(MANAGER))

        a = w.machine("maca")
        r = a.at(T0)
        self.assertEqual(r.json["action"], "take", r)
        self.assertEqual((w.lease()["holder"], w.lease()["term"]), ("maca", 1))
        self.assertTrue(a.started(MANAGER))
        self.assertIn("--channels", manager_starts(a)[0])

    def test_who_is_in_charge_is_the_profiles_answer(self):
        w = World(self, **{"machines.in_charge": "macb"})
        a, b = w.machine("maca"), w.machine("macb")
        self.assertEqual(a.at(T0).json["action"], "wait")
        self.assertEqual(b.at(T0).json["action"], "take")

    def test_the_holder_renews_and_restarts_a_dead_manager_the_other_machine_stands_by_with_no_session(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        renew = a.at(plus(5))
        self.assertEqual(renew.json["action"], "renew")
        self.assertEqual(stamp(w.lease()["renewed_at"]), stamp(plus(5)))

        sb = b.at(plus(6))
        self.assertEqual((sb.json["action"], sb.json["relay"]), ("stand-by", "unchanged"))
        self.assertEqual((b.names(), b.bg_calls()), ([], []))                  # its watcher takes the orders
        self.assertEqual(sb.json["orders"], {"ok": True, "taken": []})

        a.set_sessions([])                                                     # the manager crashed on A
        back = a.at(plus(10))
        self.assertEqual(back.json["action"], "start+renew")
        self.assertEqual(a.names(), [MANAGER])

    def test_a_stale_lease_moves_to_the_standby_which_lets_the_owner_alone_through(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        access(a, {"dmPolicy": "allowlist", "allowFrom": ["777"]})
        a.at(T0)
        self.assertEqual(w.lease()["owner_chat_id"], "777")
        b.at(plus(5))

        self.assertEqual(b.at(plus(14)).json["action"], "stand-by")             # 14 min: not stale yet
        take = b.at(plus(16))
        self.assertEqual(take.json["action"], "take", take)
        lease = w.lease()
        self.assertEqual((lease["holder"], lease["term"], lease["taken_from"]), ("macb", 2, "maca"))
        self.assertEqual(b.names(), [MANAGER])                                  # relay stopped, manager started
        self.assertEqual((access(b)["dmPolicy"], access(b)["allowFrom"]), ("allowlist", ["777"]))

        # A wakes with its manager still running: it finds the lease elsewhere and stops it.
        wake = a.at(plus(17))
        self.assertEqual(wake.json["action"], "stop")
        self.assertEqual(a.names(), [])
        # ...and never takes it back by itself while B renews.
        b.at(plus(20))
        self.assertEqual(a.at(plus(25)).json["action"], "stand-by")
        self.assertEqual(w.lease()["holder"], "macb")

    def test_how_long_before_a_takeover_is_the_profiles_answer(self):
        w = World(self, **{"machines.takeover_minutes": 30})
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        self.assertEqual(b.at(plus(16)).json["action"], "stand-by")
        self.assertEqual(b.at(plus(31)).json["action"], "take")

    def test_a_write_based_on_a_lease_that_has_since_moved_is_refused(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        stale = subprocess.run(["git", "--git-dir", w.origin, "rev-parse", "refs/zuuba/lease"],
                               capture_output=True, text=True).stdout.strip()
        git(b.repo, "fetch", "-q", "origin", "refs/zuuba/lease")               # B has read the lease...
        a.at(plus(5))                                                         # ...then A renews: it moves on
        r = subprocess.run([sys.executable, "-c", "\n".join([
            "import sys; sys.path.insert(0, sys.argv[1]); import refs",
            "print(refs.write(sys.argv[2], refs.LEASE, sys.argv[3], {'holder': 'macb', 'term': 2, 'renewed_at': 'x'}))"]),
            k.ENGINE, b.repo, stale], env=b.env, capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "False", r.stderr)
        self.assertEqual(w.lease()["holder"], "maca")

    def test_an_unreachable_origin_changes_nothing(self):
        w = World(self)
        a = w.machine("maca")
        git(a.repo, "remote", "set-url", "origin", os.path.join(w.root, "gone.git"))
        r = a.at(T0)
        self.assertEqual(r.json["action"], "none")
        self.assertFalse(a.started(MANAGER))

    def test_pause_stops_the_manager_on_every_machine_until_resume_which_takes_the_lease_where_it_is_run(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        b.at(plus(1))
        self.assertTrue(a.at(plus(2), "lease", "pause").json["paused"])
        self.assertEqual(a.at(plus(3)).json["action"], "paused")
        self.assertEqual(a.names(), [])
        self.assertEqual(b.at(plus(30)).json["action"], "paused")               # stale, but paused: nobody takes it
        self.assertEqual(b.names(), [])
        res = b.at(plus(31), "lease", "resume")
        self.assertEqual((res.json["paused"], res.json["holder"]), (False, "macb"))
        self.assertEqual(b.at(plus(32)).json["action"], "start+renew")

    def test_resume_is_refused_while_the_manager_is_not_paused(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        r = b.at(plus(1), "lease", "resume")                                   # it would steal it from a running machine
        self.assertFalse(r.json["ok"])
        self.assertRegex(r.json["error"], "isn't paused.*maca")
        self.assertEqual(w.lease()["holder"], "maca")

    def test_letting_the_owner_through_never_widens_a_list_that_exists_or_reopens_a_bot_turned_off(self):
        for theirs in ({"dmPolicy": "allowlist", "allowFrom": ["555", "888"]},
                       {"dmPolicy": "disabled", "allowFrom": [], "groups": {}, "pending": {}}):
            w = World(self)
            a, b = w.machine("maca"), w.machine("macb")
            access(a, {"allowFrom": ["777"]})
            access(b, theirs)
            a.at(T0)
            self.assertEqual(b.at(plus(20)).json["action"], "take")
            self.assertEqual(access(b), theirs)

    def test_a_timestamp_with_no_zone_reads_as_stale(self):
        r = subprocess.run([sys.executable, "-c", "import sys, datetime as d; sys.path.insert(0, sys.argv[1]); import failover; "
                            "print(failover.lease_age_s({'renewed_at': '2026-11-26T10:00:00'}, d.datetime.now(d.timezone.utc)))",
                            k.ENGINE], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "inf", r.stderr)

    def test_a_backup_outage_is_told_and_one_that_returns_soon_after_the_primary_came_back_is_a_counted_relapse(self):
        code = "\n".join([
            "import json, sys, datetime as d",
            "sys.path.insert(0, sys.argv[1])",
            "import manager_inbox",
            "now = d.datetime.fromisoformat(sys.argv[2])",
            "ago = lambda h: (now - d.timedelta(hours=h)).isoformat()",
            "leases = [None, {}, {'manager_outage': {'since': ago(5), 'back_at': None}},",
            "          {'manager_outage': {'since': ago(5), 'back_at': ago(1), 'back_told': True}},",
            "          {'manager_outage': {'since': ago(5), 'back_at': ago(1), 'back_told': True, 'relapses': 1}},",
            "          {'manager_outage': {'since': ago(5), 'back_at': ago(3), 'back_told': True}}]",
            "print(json.dumps([manager_inbox.begin_outage(lease, now) for lease in leases]))"])
        r = subprocess.run([sys.executable, "-c", code, k.ENGINE, T0], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        fresh = {"since": T0, "back_at": None}
        five = (k.dt.datetime.fromisoformat(T0) - k.dt.timedelta(hours=5)).isoformat()
        self.assertEqual(json.loads(r.stdout), [
            [fresh, True], [fresh, True],
            [{"since": five, "back_at": None}, False],
            # An hour after it came back: a relapse, told again and counted, so the next return waits longer.
            [{"since": five, "back_at": None, "back_told": False, "relapses": 1, "relapsed_at": T0}, True],
            [{"since": five, "back_at": None, "back_told": False, "relapses": 2, "relapsed_at": T0}, True],
            [fresh, True]])                                                 # three hours after: a new outage

    def test_one_watch_at_a_time_per_machine(self):
        w = World(self)
        a = w.machine("maca")
        lock_holder(self, a)
        self.assertEqual(a.at(T0).json["action"], "busy")
        self.assertFalse(a.started(MANAGER))

    def test_a_takeover_tells_the_owner_on_the_chat_channel(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        access(a, {"allowFrom": ["777"]})
        os.makedirs(os.path.join(b.dir, "telegram"))
        with open(os.path.join(b.dir, "telegram", ".env"), "w") as fh:
            fh.write("TELEGRAM_BOT_TOKEN=123:abc\n")
        a.at(T0)
        got = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                got.append((self.path, body))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"ok":true,"result":{"message_id":1}}')

            def log_message(self, *_args):
                pass
        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            out = b.run("watch", ZUUBA_TEST_NOW=plus(20), ZUUBA_NO_NOTIFY=None,
                        ZUUBA_TELEGRAM_API="http://127.0.0.1:%d" % server.server_address[1])
        finally:
            server.shutdown()
            server.server_close()
        self.assertTrue(out.json["notified"], out)
        self.assertEqual(got[0][0], "/bot123:abc/sendMessage")
        form = urllib.parse.parse_qs(got[0][1])
        self.assertEqual(form["chat_id"], ["777"])
        self.assertEqual(form["parse_mode"], ["HTML"])
        self.assertRegex(form["text"][0], "Zuuba moved to macb.*move to maca")

    def test_a_holder_that_cannot_reach_origin_for_a_full_takeover_time_fences_itself(self):
        w = World(self)
        a = w.machine("maca")
        a.at(T0)
        self.assertEqual(a.names(), [MANAGER])
        git(a.repo, "remote", "set-url", "origin", os.path.join(w.root, "gone.git"))
        early = a.at(plus(10))
        self.assertEqual(early.json["action"], "none")
        self.assertEqual(a.names(), [MANAGER])                                 # not stale yet: keep going
        late = a.at(plus(16))
        self.assertEqual(late.json["action"], "fenced", late)
        self.assertEqual(a.names(), [])

    def renewal_lands_unconfirmed(self, box):
        """`box`'s next lease push reaches origin, then git exits 128 (the connection dropped) and the look at
        whether it landed cannot start (EAGAIN). The env to run that watch with."""
        flag, site = os.path.join(box.dir, "pushed.flag"), k.tmp(self, "zuuba-site-")
        with open(os.path.join(site, "sitecustomize.py"), "w") as fh:
            fh.write("\n".join([
                "import os, subprocess",
                "_run = subprocess.run",
                "def run(args, *a, **kw):",
                "    flag = os.environ.get('STUB_LS_FLAG')",
                "    if flag and isinstance(args, list) and 'ls-remote' in args and os.path.exists(flag):",
                "        os.remove(flag)",
                "        raise OSError(11, 'Resource temporarily unavailable')",
                "    return _run(args, *a, **kw)",
                "subprocess.run = run", ""]))
        k.write_stub(os.path.join(box.bin, "git"), "\n".join([
            "#!/bin/sh", '"%s" "$@"; rc=$?' % shutil.which("git"),
            'case "$*" in *push*refs/zuuba/lease*) [ -n "$STUB_LS_FLAG" ] && { touch "$STUB_LS_FLAG"; exit 128; };; esac',
            "exit $rc", ""]))
        return {"STUB_LS_FLAG": flag, "PYTHONPATH": site}

    def test_a_renewal_that_may_have_landed_is_never_called_lost_so_the_fence_still_holds(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        b.at(plus(1))
        self.assertEqual(a.names(), [MANAGER])
        r = a.run("watch", ZUUBA_TEST_NOW=plus(5), **self.renewal_lands_unconfirmed(a))
        self.assertNotEqual((r.json or {}).get("action"), "lost", r)
        self.assertTrue(a.state()["last_holder_me"])
        git(a.repo, "remote", "set-url", "origin", os.path.join(w.root, "gone.git"))   # then maca loses the code host
        late = a.at(plus(21))
        self.assertEqual(late.json["action"], "fenced", late)                  # never two managers
        self.assertEqual(a.names(), [])

    def test_a_first_renewal_after_a_handoff_that_may_have_landed_still_arms_the_fence(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        b.at(plus(1))
        self.assertTrue(a.at(plus(2), "lease", "handoff", "--to", "macb").json["handed_off"])
        a.at(plus(3))                                                         # maca stops its manager
        first = b.run("watch", ZUUBA_TEST_NOW=plus(4), **self.renewal_lands_unconfirmed(b))
        self.assertEqual(b.names(), [MANAGER], first)                         # started before the renewal
        self.assertTrue(b.state()["last_holder_me"])
        git(b.repo, "remote", "set-url", "origin", os.path.join(w.root, "gone.git"))   # then macb loses the code host
        late = b.at(plus(16))                                                 # from its last confirmed look, +1
        self.assertEqual(late.json["action"], "fenced", late)
        self.assertEqual(b.names(), [])                                       # before maca may take over (+19)

    def test_a_standby_that_cannot_reach_origin_never_fences_anything(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        b.at(plus(1))
        b.set_sessions([{"name": MANAGER, "sessionId": "sess-m", "status": "working"}])
        git(b.repo, "remote", "set-url", "origin", os.path.join(w.root, "gone.git"))
        self.assertEqual(b.at(plus(30)).json["action"], "none")
        self.assertEqual(b.names(), [MANAGER])

    def test_a_holder_whose_manager_keeps_failing_to_start_lets_the_lease_lapse_after_3_tries(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        a.set_sessions([])
        r1 = a.run("watch", STUB_BG_FAIL="1", ZUUBA_TEST_NOW=plus(5))
        self.assertEqual(r1.json["start_failures"], 1)
        self.assertEqual(stamp(w.lease()["renewed_at"]), stamp(plus(5)))        # tries 1-2 still renew
        a.run("watch", STUB_BG_FAIL="1", ZUUBA_TEST_NOW=plus(10))
        r3 = a.run("watch", STUB_BG_FAIL="1", ZUUBA_TEST_NOW=plus(15))
        self.assertEqual(r3.json["action"], "lapse")
        self.assertEqual(stamp(w.lease()["renewed_at"]), stamp(plus(10)))       # not renewed at try 3
        self.assertEqual(b.at(plus(26)).json["action"], "take")

    def test_a_lease_write_that_landed_is_not_reported_as_lost_when_git_still_exits_non_zero(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        b.at(plus(1))
        # B's git: every push reaches origin, then exits 128 as a dropped connection does.
        real = subprocess.run(["which", "git"], capture_output=True, text=True).stdout.strip()
        k.write_stub(os.path.join(b.bin, "git"), "#!/bin/sh\n\"%s\" \"$@\"; rc=$?\n" % real
                     + "if [ \"$rc\" = 0 ] && [ -n \"$STUB_PUSH_LIES\" ]; then for x in \"$@\"; do\n"
                     + "  [ \"$x\" = push ] && { echo 'fatal: the remote end hung up unexpectedly' >&2; exit 128; }\n"
                     + "done; fi\nexit $rc\n")
        take = b.run("watch", STUB_PUSH_LIES="1", ZUUBA_TEST_NOW=plus(20))
        self.assertEqual(take.json["action"], "take", take)
        self.assertEqual((w.lease()["holder"], w.lease()["term"]), ("macb", 2))
        self.assertEqual(b.names(), [MANAGER])
        self.assertEqual(b.run("watch", STUB_PUSH_LIES="1", ZUUBA_TEST_NOW=plus(25)).json["action"], "renew")

    def test_a_machine_that_stands_by_stops_a_relay_left_running_and_starts_none(self):
        w = World(self)
        a = w.machine("maca")
        a.at(T0)
        stray = {"name": RELAY_B, "id": "beef0001", "sessionId": "beef0001-x", "status": "idle", "kind": "background"}
        b = w.machine("macb", sessions=[stray])
        for when in (plus(1), plus(6)):
            sb = b.at(when)
            self.assertEqual(sb.json["action"], "stand-by", sb)
            self.assertEqual(b.names(), [])
        self.assertEqual(b.stops(), [["stop", "beef0001"]])
        self.assertEqual(b.bg_calls(), [])                                     # no relay is ever started

    def test_a_machine_that_holds_the_lease_stops_a_relay_left_running_beside_the_manager(self):
        w = World(self)
        stray = {"name": RELAY_A, "id": "beef0001", "sessionId": "beef0001-x", "status": "idle", "kind": "background"}
        a = w.machine("maca", sessions=[stray])
        self.assertEqual(a.at(T0).json["action"], "take")
        self.assertEqual(a.names(), [MANAGER])
        a.set_sessions(a.sessions() + [dict(stray, id="beef0002", sessionId="beef0002-x")])
        renew = a.at(plus(5))
        self.assertEqual((renew.json["action"], renew.json["relay"]), ("renew", "stopped"))
        self.assertEqual(a.names(), [MANAGER])


class Install(unittest.TestCase):
    def test_install_records_which_machine_this_is_and_a_job_firing_every_few_minutes_not_at_load(self):
        w = World(self)
        a = w.machine("maca")
        self.assertEqual(a.state("machine.json"), {"machine_version": 1, "project": "demo", "name": "maca", "checkout": a.repo})
        self.assertRegex(a.state()["install_id"], "^[0-9a-f]{32}$")
        with open(os.path.join(a.dir, "LaunchAgents", "zuuba.demo.watch.plist")) as fh:
            plist = fh.read()
        # Calendar minutes, not an interval: a missed interval is dropped
        # during sleep, a calendar slot fires once on wake.
        for m in (0, 5, 55):
            self.assertIn("<dict><key>Minute</key><integer>%d</integer></dict>" % m, plist)
        self.assertNotIn("<integer>3</integer>", plist)
        self.assertNotIn("StartInterval", plist)
        self.assertIn("<string>/usr/bin/python3</string>", plist)
        self.assertIn("<key>RunAtLoad</key><false/>", plist)
        self.assertIn("<string>%s</string><string>watch</string>" % k.ZUUBA, plist)
        # The job finds the project through its state folder.
        self.assertIn("<key>ZUUBA_HOME</key><string>%s</string>" % a.home, plist)
        again = a.run("install")                                              # idempotent, and the name is remembered
        self.assertEqual((again.status, again.json["machine"], again.json["role"]), (0, "maca", "main"))

    def test_how_often_the_job_fires_is_the_profiles_answer(self):
        w = World(self, **{"machines.watch_minutes": 10, "machines.takeover_minutes": 30})
        a = w.machine("maca")
        with open(os.path.join(a.dir, "LaunchAgents", "zuuba.demo.watch.plist")) as fh:
            plist = fh.read()
        self.assertEqual(plist.count("<key>Minute</key>"), 6)

    def test_a_machine_must_be_one_the_profile_lists_under_one_name(self):
        w = World(self)
        m = w.machine("tower", install=False)
        self.assertEqual(m.run("install").status, 2)                           # which machine?
        r = m.run("install", "--name", "tower")
        self.assertEqual(r.status, 2)
        self.assertRegex(r.json["error"], "tower is not in the profile's machines list")
        self.assertEqual(m.run("install", "--name", "macc").status, 0)
        clash = m.run("install", "--name", "macb")
        self.assertEqual(clash.status, 2)
        self.assertRegex(clash.json["error"], "already installed as macc")

    def test_install_fails_loudly_when_the_machine_will_not_load_the_job(self):
        w = World(self)
        a = w.machine("maca")
        fake = os.path.join(a.bin, "launchctl")
        k.write_stub(fake, "#!/bin/sh\n[ \"$1\" = bootstrap ] && { echo 'Bootstrap failed: 5: Input/output error' >&2; exit 5; }\nexit 0\n")
        r = a.run("install", ZUUBA_LAUNCHCTL=fake, ZUUBA_NO_LAUNCHCTL=None)
        self.assertEqual(r.status, 1)
        self.assertRegex(r.json["error"], "did not load the watcher.*Input/output error")

    def test_a_second_machine_with_the_same_name_is_refused_at_install(self):
        w = World(self)
        a = w.machine("maca")
        a.at(T0)
        twin = w.machine("twin", install=False)
        clash = twin.run("install", "--name", "maca", ZUUBA_TEST_NOW=plus(2))
        self.assertEqual(clash.status, 1)
        self.assertRegex(clash.json["error"], "already runs Zuuba under the name 'maca'")
        other = twin.run("install", "--name", "macc", ZUUBA_TEST_NOW=plus(2))
        self.assertEqual(other.json["machine"], "macc", other)

    def test_a_second_machine_with_the_same_name_is_never_renewed_for_whatever_the_order(self):
        w = World(self)
        # The twin installs first, before any lease exists, so install can't refuse it.
        twin = w.machine("twin", install=False)
        twin.run("install", "--name", "maca", ZUUBA_TEST_NOW=T0)
        a = w.machine("maca")
        a.at(T0)                                                              # the real maca takes the lease
        renewed_by = w.lease()["holder_install"]
        self.assertTrue(renewed_by)
        r = twin.at(plus(2))
        self.assertEqual(r.json["action"], "twin", r)
        self.assertEqual(w.lease()["holder_install"], renewed_by)              # the twin renewed nothing
        self.assertEqual(manager_starts(twin), [])
        self.assertIn("notified", r.json)                                     # the owner is told by the twin...
        holder = a.at(plus(3)).json
        self.assertEqual((holder["action"], holder.get("twin")), ("renew", True), holder)
        self.assertNotIn("notified", holder)                                  # ...and not again by the holder

    def test_two_machines_standing_by_under_one_name_are_reported_to_the_owner_once(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)                                                              # maca is in charge
        twin = w.machine("twin", install=False)
        twin.run("install", "--name", "macb", ZUUBA_TEST_NOW=T0)
        self.assertNotIn("twin", b.at(plus(1)).json)
        self.assertNotIn("twin", twin.at(plus(2)).json)                      # no check-in of its own yet to compare
        told = b.at(plus(3)).json                                             # the twin checked in since macb did
        self.assertEqual((told["action"], told.get("twin")), ("stand-by", True), told)
        self.assertIn("notified", told)
        # macb rewrites its check-in between passes (an escalation opened, a reply delivered): the mark stays.
        refresh = ("import sys; sys.path.insert(0, %r); import context, delegate; "
                   "delegate._refresh_checkin(context.Context())" % k.ENGINE)
        p = subprocess.run([sys.executable, "-c", refresh], cwd=b.repo, env=dict(b.env, ZUUBA_TEST_NOW=plus(3.5)),
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(w.ref("refs/zuuba/checkin/macb").get("twin_told"))
        other = twin.at(plus(4)).json
        self.assertTrue(other.get("twin"))                                    # the twin sees it the other way round...
        self.assertNotIn("notified", other)                                   # ...and stays quiet: macb said so
        again = b.at(plus(5)).json
        self.assertTrue(again.get("twin"))
        self.assertNotIn("notified", again)                                   # told once
        # The twin goes away for longer than the takeover time, then comes back: told again.
        a.at(plus(18))
        a.at(plus(33))                                                        # maca stays in charge
        self.assertNotIn("twin", b.at(plus(21)).json)
        self.assertNotIn("twin", b.at(plus(36)).json)
        back = twin.at(plus(40)).json
        self.assertEqual((back["action"], back.get("twin")), ("stand-by", True), back)
        self.assertIn("notified", back)

    def test_a_name_freed_by_a_rename_and_taken_by_another_rename_is_no_twin(self):
        w = World(self)
        a, b, c = w.machine("maca"), w.machine("macb"), w.machine("macc")
        a.at(T0)
        b.at(plus(1))
        c.at(plus(2))
        self.assertEqual(c.at(plus(3), "rename", "desk-2").status, 0)
        renamed = b.at(plus(4), "rename", "macc")                             # macc's check-in is still fresh
        self.assertEqual(renamed.status, 0, renamed)
        b.at(plus(5)), c.at(plus(6)), b.at(plus(7))
        for box in (b, c):                                                     # the renames' own passes included
            with open(os.path.join(box.home, "watch.log")) as fh:
                passes = [json.loads(line) for line in fh if line.strip()]
            self.assertFalse([p for p in passes if "twin" in p or "notified" in p], passes)


class Restart(unittest.TestCase):
    def test_with_no_manager_running_it_starts_one_keeps_the_lease_and_says_so_in_one_line(self):
        w = World(self)
        a = w.machine("maca")
        a.at(T0)
        a.set_sessions([])                                                    # the manager died on A
        r = a.at(plus(3), "restart")
        self.assertEqual(r.status, 0, r)
        self.assertEqual((r.json["message"], r.json["new_id"]), ("No Zuuba was running, started abcd0002", "abcd0002"))
        self.assertEqual(a.stops(), [])
        self.assertEqual(a.names(), [MANAGER])
        self.assertEqual((w.lease()["holder"], w.lease()["term"]), ("maca", 1))
        self.assertEqual(stamp(w.lease()["renewed_at"]), stamp(plus(3)))

    def test_it_stops_the_running_manager_waits_for_it_to_go_then_starts_a_fresh_one_on_the_same_lease(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)                                                              # manager abcd0001 on A
        b.at(plus(1))
        r = a.at(plus(3), "restart")
        self.assertEqual(r.status, 0, r)
        self.assertEqual(r.json["message"], "Stopped old Zuuba abcd0001, started new abcd0002")
        calls = a.calls()
        stop_at = next(i for i, c in enumerate(calls) if c[0] == "stop")
        start_at = max(i for i, c in enumerate(calls) if "/zuuba run" in c)
        self.assertLess(stop_at, start_at, "stopped before the new one started")
        self.assertEqual(len(manager_starts(a)), 2)                            # the first take, then exactly one more
        self.assertEqual([s["id"] for s in a.sessions()], ["abcd0002"])
        # Same holder, same term: no takeover. Renewed now, so at +17 min B still
        # stands by (from T0 alone the lease would be 17 min stale and B would take it).
        lease = w.lease()
        self.assertEqual((lease["holder"], lease["term"], lease["taken_from"]), ("maca", 1, None))
        self.assertEqual(b.at(plus(17)).json["action"], "stand-by")
        self.assertEqual(w.lease()["holder"], "maca")

    def test_it_falls_back_to_the_short_id_when_stopping_by_name_fails(self):
        w = World(self)
        a = w.machine("maca")
        a.at(T0)
        r = a.run("restart", ZUUBA_TEST_NOW=plus(3), STUB_STOP_NAME_FAILS="1")
        self.assertEqual(r.status, 0, r)
        self.assertEqual(a.stops(), [["stop", MANAGER], ["stop", "abcd0001"]])
        self.assertEqual(r.json["message"], "Stopped old Zuuba abcd0001, started new abcd0002")
        self.assertEqual(a.names(), [MANAGER])

    def test_it_waits_for_a_stopped_manager_to_leave_the_list_before_starting_the_new_one(self):
        w = World(self)
        a = w.machine("maca")
        a.at(T0)
        r = a.run("restart", ZUUBA_TEST_NOW=plus(3), STUB_STOP_LINGER="3")
        self.assertEqual(r.status, 0, r)
        self.assertEqual(r.json["message"], "Stopped old Zuuba abcd0001, started new abcd0002")
        self.assertEqual([s["id"] for s in a.sessions()], ["abcd0002"])

    def test_it_never_starts_beside_a_manager_it_could_not_stop(self):
        w = World(self)
        a = w.machine("maca")
        a.at(T0)
        r = a.run("restart", ZUUBA_TEST_NOW=plus(3), STUB_STOP_LINGER="1000", ZUUBA_STOP_WAIT_S="1")
        self.assertEqual(r.status, 1, r)
        self.assertRegex(r.json["error"], "could not stop Zuuba abcd0001.*started nothing")
        self.assertEqual(len(manager_starts(a)), 1)                            # only the original take

    def test_it_retries_a_stop_that_fails_for_a_moment_and_takes_a_failed_stop_whose_session_is_gone_as_stopped(self):
        w = World(self)
        a = w.machine("maca")
        a.at(T0)
        r = a.run("restart", ZUUBA_TEST_NOW=plus(3), STUB_STOP_TRANSIENT="3")
        self.assertEqual(r.status, 0, r)
        self.assertEqual(a.stops(), [["stop", MANAGER]] + [["stop", "abcd0001"]] * 3)
        self.assertEqual(r.json["message"], "Stopped old Zuuba abcd0001, started new abcd0002")

        r2 = a.run("restart", ZUUBA_TEST_NOW=plus(4), STUB_STOP_KILLS_THEN_FAILS="1")
        self.assertEqual(r2.status, 0, r2)
        self.assertEqual(r2.json["message"], "Stopped old Zuuba abcd0002, started new abcd0003")
        self.assertEqual(a.stops()[4:], [["stop", MANAGER]])

    def test_it_holds_the_watch_lock_from_the_stop_to_the_start(self):
        w = World(self)
        a = w.machine("maca")
        a.at(T0)
        r = a.run("restart", ZUUBA_TEST_NOW=plus(3), STUB_STOP_RUNS_WATCH=k.ZUUBA)
        self.assertEqual(r.status, 0, r)
        with open(os.path.join(a.dir, "watch-mid-restart.json")) as fh:
            self.assertEqual(json.load(fh)["action"], "busy")                  # a watch firing in the gap stands aside
        self.assertEqual(a.names(), [MANAGER])

    def test_with_nothing_to_run_here_it_exits_0(self):
        w = World(self)
        b = w.machine("macb")
        early = b.at(T0, "restart")                                           # no lease yet on a standby
        self.assertEqual(early.status, 0, early)
        self.assertEqual(early.json["message"], "started nothing: no machine runs Zuuba yet; start it on the machine in charge first")
        self.assertEqual(b.names(), [])

        a = w.machine("maca")
        a.at(plus(1))
        a.at(plus(2), "lease", "pause")
        a.set_sessions([{"name": MANAGER, "id": "abcd0001", "sessionId": "abcd0001-sess", "status": "idle"}])
        paused = a.at(plus(3), "restart")                                     # the user paused Zuuba
        self.assertEqual(paused.status, 0, paused)
        self.assertRegex(paused.json["message"], "^Stopped old Zuuba abcd0001; started nothing: Zuuba is paused on every machine")
        self.assertEqual(a.names(), [])

    def test_on_a_machine_that_no_longer_holds_the_lease_it_stops_the_manager_and_starts_nothing(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        b.at(plus(1))
        self.assertTrue(a.at(plus(1), "lease", "handoff", "--to", "macb").json["handed_off"])   # B holds it now
        r = a.at(plus(2), "restart")
        self.assertEqual(r.status, 0, r)
        self.assertEqual((r.json["ok"], r.json["restarted"]), (True, False))
        self.assertEqual(r.json["message"], "Stopped old Zuuba abcd0001; started nothing: Zuuba runs on macb; this "
                                            "machine stands by and its watcher carries out the orders sent here")
        self.assertEqual(a.names(), [])

    def test_on_a_standby_it_stops_a_relay_left_from_before_and_starts_nothing(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        b.at(plus(1))
        b.set_sessions([{"name": RELAY_B, "id": "beef0001", "sessionId": "beef0001-x", "status": "idle",
                         "kind": "background"}])
        r = b.at(plus(3), "restart")
        self.assertEqual(r.status, 0, r)
        self.assertRegex(r.json["message"], "^Stopped old Zuuba relay beef0001; started nothing: Zuuba runs on maca")
        self.assertEqual(b.names(), [])
        self.assertEqual(b.bg_calls(), [])
        self.assertEqual(w.lease()["holder"], "maca")

    def test_it_leaves_the_running_manager_alone_while_a_watch_holds_the_lock_or_origin_is_unreachable(self):
        w = World(self)
        a = w.machine("maca")
        a.at(T0)
        release = lock_holder(self, a)
        busy = a.run("restart", ZUUBA_TEST_NOW=plus(3), ZUUBA_LOCK_WAIT_S="1")
        self.assertEqual(busy.status, 1)
        self.assertRegex(busy.json["error"], "watch is running")
        release()
        git(a.repo, "remote", "set-url", "origin", os.path.join(w.root, "gone.git"))
        blind = a.at(plus(4), "restart")
        self.assertEqual(blind.status, 1)
        self.assertRegex(blind.json["error"], "^left the running Zuuba alone: cannot reach origin")
        self.assertEqual(a.stops(), [])
        self.assertEqual(a.names(), [MANAGER])

    def test_dry_run_names_what_it_would_stop_and_touches_nothing(self):
        w = World(self)
        a = w.machine("maca")
        a.at(T0)
        before = len(a.calls())
        r = a.at(plus(3), "restart", "--dry-run")
        self.assertEqual(r.json["message"], "Would stop Zuuba abcd0001 and start a fresh one")
        self.assertEqual([c[0] for c in a.calls()[before:]], ["agents"])
        a.set_sessions([])
        self.assertEqual(a.at(plus(4), "restart", "--dry-run").json["message"], "No Zuuba is running; would start one")


class DryRunWritesNothing(unittest.TestCase):
    def test_a_dry_watch_leaves_this_machines_check_in_alone(self):
        w = World(self)
        a = w.machine("maca")
        a.at(T0)
        before = w.ref("refs/zuuba/checkin/maca")
        self.assertIsNotNone(before)
        r = a.at(plus(1), "watch", "--dry-run")
        self.assertFalse(r.json["checked_in"])
        self.assertEqual(w.ref("refs/zuuba/checkin/maca"), before)


class StopWorker(unittest.TestCase):
    def test_a_worker_is_stopped_by_name_else_by_id_and_only_a_worker(self):
        w = World(self)
        a = w.machine("maca")
        a.run("spawn", "demo-w-1-loop", "--brief", a.brief())
        a.run("spawn", "demo-w-2-fine", "--brief", a.brief())
        r = a.run("stop", "demo-w-1-loop", STUB_STOP_NAME_FAILS="1")
        self.assertEqual((r.status, r.json["stopped"]), (0, True))
        self.assertEqual(a.stops(), [["stop", "demo-w-1-loop"], ["stop", "abcd0001"]])
        self.assertEqual(a.names(), ["demo-w-2-fine"])
        gone = a.run("stop", "demo-w-1-loop")
        self.assertEqual((gone.json["ok"], gone.json["stopped"]), (True, False))
        stuck = a.run("stop", "demo-w-2-fine", STUB_STOP_LINGER="1000", ZUUBA_STOP_WAIT_S="1")
        self.assertEqual((stuck.json["ok"], stuck.json["stopped"]), (False, False))
        a.at(T0)                                                              # the manager is running now
        self.assertEqual(a.run("stop", "zuuba-demo").status, 2)
        self.assertIn("zuuba-demo", a.names())


class Rename(unittest.TestCase):
    def test_on_the_holder_the_lease_moves_with_it_and_nothing_fails_over(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        b.at(plus(1))
        r = a.at(plus(2), "rename", "Desk 1")
        self.assertEqual(r.status, 0, r)
        self.assertEqual((r.json["to"], r.json["lease_renamed"], r.json["action"]), ("desk-1", True, "renew"))
        self.assertEqual((w.lease()["holder"], w.lease()["term"]), ("desk-1", 1))
        self.assertEqual(a.state("machine.json")["name"], "desk-1")
        self.assertEqual(a.at(plus(5)).json["action"], "renew")
        self.assertEqual(len(manager_starts(a)), 1)                            # the same manager throughout
        self.assertEqual(a.names(), [MANAGER])
        self.assertEqual(b.at(plus(6)).json["action"], "stand-by")

    def test_on_a_standby_a_relay_under_the_old_name_is_stopped_and_the_lease_is_left_alone(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        b.at(plus(1))
        b.set_sessions([{"name": RELAY_B, "id": "beef0001", "sessionId": "beef0001-x", "status": "idle",
                         "kind": "background"}])
        r = b.at(plus(2), "rename", "desk-2")
        self.assertEqual(r.status, 0, r)
        self.assertFalse(r.json["lease_renamed"])
        self.assertEqual((b.names(), b.bg_calls()), ([], []))
        self.assertEqual(w.lease()["holder"], "maca")
        self.assertEqual(b.at(plus(5)).json["action"], "stand-by")
        self.assertEqual([h["host"] for h in a.at(plus(5), "lease", "status").json["checked_in"]], ["desk-2"])

    def test_a_name_the_lease_gives_another_machine_or_the_profile_does_not_list_is_refused(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        b.at(plus(1))
        clash = b.at(plus(2), "rename", "maca")
        self.assertEqual(clash.status, 1, clash)
        self.assertRegex(clash.json["error"], "already uses the name maca")
        unlisted = b.at(plus(3), "rename", "tower")
        self.assertEqual(unlisted.status, 1)
        self.assertRegex(unlisted.json["error"], "tower is not in the profile's machines list")
        self.assertEqual(b.at(plus(4), "rename", "!!!").status, 2)
        self.assertEqual(b.state("machine.json")["name"], "macb")
        self.assertEqual(b.names(), [])
        self.assertEqual(w.lease()["holder"], "maca")


class Handoff(unittest.TestCase):
    def test_only_the_holder_hands_off_and_the_named_machine_then_starts_the_manager(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        b.at(plus(1))                                                         # standing by checks B in
        self.assertRegex(b.at(plus(1), "lease", "handoff", "--to", "macb").json["error"], "does not hold")
        h = a.at(plus(2), "lease", "handoff", "--to", "macb")
        self.assertTrue(h.json["handed_off"])
        self.assertIsNone(w.lease()["holder_install"])                         # the target's install isn't known yet
        self.assertEqual(b.at(plus(3)).json["action"], "start+renew")
        self.assertEqual(b.names(), [MANAGER])
        self.assertEqual(w.lease()["holder_install"], b.state()["install_id"])  # its first renew stamps it

    def test_a_handoff_names_only_a_machine_that_checked_in_lately_and_the_refusal_lists_the_ones_that_have(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        never = a.at(plus(1), "lease", "handoff", "--to", "macb")              # B is installed, but no watch of its has run
        self.assertFalse(never.json["handed_off"], never)
        self.assertRegex(never.json["error"], "no machine named macb has checked in within 15 min; no other machine has")
        b.at(plus(2))                                                         # standing by checks B in
        typo = a.at(plus(3), "lease", "handoff", "--to", "b")
        self.assertFalse(typo.json["handed_off"], typo)
        self.assertRegex(typo.json["error"], r"no machine named b has checked in.*machines that have: macb \(1 min ago\)")
        self.assertEqual([h["host"] for h in a.at(plus(3), "lease", "status").json["checked_in"]], ["macb"])
        late = a.at(plus(18), "lease", "handoff", "--to", "macb")              # B's check-in is 16 min old now
        self.assertFalse(late.json["handed_off"], late)
        self.assertEqual((w.lease()["holder"], w.lease()["term"]), ("maca", 1))

    def test_a_handoff_never_goes_to_the_old_name_of_a_standby_renamed_since(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        a.at(T0)
        b.at(plus(1))
        self.assertEqual(b.at(plus(2), "rename", "desk-2").status, 0)
        old = a.at(plus(3), "lease", "handoff", "--to", "macb")                # its macb check-in is only 2 min old
        self.assertFalse(old.json["handed_off"], old)
        self.assertRegex(old.json["error"], r"machines that have: desk-2 \(1 min ago\)$")
        self.assertTrue(a.at(plus(4), "lease", "handoff", "--to", "desk-2").json["handed_off"])


if __name__ == "__main__":
    unittest.main()
