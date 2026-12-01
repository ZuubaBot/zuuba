"""`zuuba checks`: one run of the project's checks for each state of the code,
holding one place in the machine's queue.

The queue: at most the machine's check_slots runs at once; the rest wait and
start in the order they arrived; a run that dies, however it dies, frees its
place; a process it leaves behind does not keep the place; a wait past the
limit, or a broken queue, runs anyway.

The ration: a repeat on the same tree, commit and file contents is not run
and the answer on record comes back; any edit is a new state; the run before
the first review also answers for the merge run; a forced run and a run that
was killed are never recorded.

Runs that must hold a place wait for a release file instead of sleeping, and
waiters are counted in the queue's folder before the next step, so no test
leans on how fast a loaded machine starts a process.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import json
import os
import signal
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as k  # noqa: E402
from testkit import git, sandbox  # noqa: E402

# The profile's check commands in these tests: each appends its name to a log
# beside the checkout and exits with $CHECK_RC, so a test can see which ran.
LOGGED = {"code_home.checks.command": "echo merge >> {checkout}/../runs.log; exit ${CHECK_RC:-0}",
          "code_home.checks.before_review": "echo before-review >> {checkout}/../runs.log; exit ${CHECK_RC:-0}",
          "code_home.checks.release": "echo release >> {checkout}/../runs.log; exit ${CHECK_RC:-0}"}
# For the queue: the command is whatever the test puts in $CHECK_JOB.
JOB = {"code_home.checks.command": 'sh -c "$CHECK_JOB"', "code_home.checks.before_review": None,
       "code_home.checks.release": None}


def runs(box):
    try:
        with open(os.path.join(box.dir, "runs.log")) as fh:
            return fh.read().split()
    except OSError:
        return []


def start(box, job, *args, **env):
    """A forced merge run in the background, so that only the queue decides
    when it starts."""
    return subprocess.Popen([sys.executable, k.ZUUBA, "checks", "merge", "--force"] + list(args), cwd=box.repo,
                            env=dict(box.env, CHECK_JOB=job, **env), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, start_new_session=True)


def finish(proc):
    stdout, stderr = proc.communicate(timeout=30)
    return proc.returncode, (json.loads(stdout) if stdout.strip() else None), stderr


def until(predicate, what, seconds=15):
    deadline = time.monotonic() + seconds
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting for " + what)
        time.sleep(0.02)


def tickets(box):
    try:
        return len([n for n in os.listdir(os.path.join(box.dir, "slots", "queue")) if not n.startswith(".")])
    except OSError:
        return 0


class Holder:
    """A run that keeps its place until release(). It also lets go when its
    folder is removed, and after 30 seconds whatever happens."""

    def __init__(self, case, box, name="held"):
        self.flag = os.path.join(box.dir, name + ".release")
        started = os.path.join(box.dir, name)
        self.proc = start(box, 'touch "%s"; i=0; while [ ! -f "%s" ] && [ -d "%s" ] && [ $i -lt 600 ]; do sleep 0.05; '
                               'i=$((i+1)); done' % (started, self.flag, box.dir))
        case.addCleanup(self.release)
        until(lambda: os.path.exists(started), name + " to start")

    def release(self):
        open(self.flag, "w").close()
        if self.proc.poll() is None:
            self.proc.communicate(timeout=30)


class Queue(unittest.TestCase):
    def test_a_run_that_measures_from_a_commit_is_told_which(self):
        sb = sandbox(self, **{"code_home.checks.release": "echo since {base} >> {checkout}/../runs.log",
                              "code_home.checks.command": "true"})
        missing = sb.run("checks", "release")
        self.assertEqual(missing.status, 2)
        self.assertRegex(missing.json["error"], "give it with --base")
        r = sb.run("checks", "release", "--base", "abc123")
        self.assertEqual(r.status, 0, r)
        self.assertEqual(runs(sb), ["since", "abc123"])
        # A command that needs no commit is not bothered by one.
        self.assertEqual(sb.run("checks", "merge", "--base", "abc123").status, 0)

    def test_never_more_runs_at_once_than_the_machine_has_places(self):
        sb = sandbox(self, **JOB)   # two places
        # Each run records how many were running when it started.
        job = ('mkdir "{d}/run.$$"; ls "{d}" | grep -c "^run\\." >> "{d}/counts"; sleep 0.6; rmdir "{d}/run.$$"'
               .format(d=sb.dir))
        t0 = time.monotonic()
        results = [finish(p) for p in [start(sb, job) for _ in range(4)]]
        for status, answer, stderr in results:
            self.assertEqual(status, 0, stderr)
            self.assertIn(answer["queue"]["place"], (1, 2))
        with open(os.path.join(sb.dir, "counts")) as fh:
            counts = [int(n) for n in fh.read().split()]
        self.assertEqual(len(counts), 4)
        self.assertLessEqual(max(counts), 2, counts)
        self.assertGreaterEqual(time.monotonic() - t0, 1.15)   # four runs of 0.6s, two at a time: two rounds

    def test_waiting_runs_start_in_the_order_they_arrived_and_load_counts_them(self):
        sb = sandbox(self, **dict(JOB, **{"machines.list.0.check_slots": 1}))
        holder = Holder(self, sb)
        waiters = []
        for i, name in enumerate("ABCDE"):
            waiters.append(start(sb, 'echo %s >> "%s/order"' % (name, sb.dir)))
            # In line before the next one arrives: the holder's ticket is gone, so waiter i makes i+1.
            until(lambda: tickets(sb) == i + 1, "waiter %s to queue" % name)
        # The engine's own reading of the queue agrees with the side that takes a place.
        self.assertEqual(sb.run("load").json["check_queue"], {"slots": 1, "held": 1, "waiting": 5})
        holder.release()
        for w in waiters:
            self.assertEqual(finish(w)[0], 0)
        with open(os.path.join(sb.dir, "order")) as fh:
            self.assertEqual(fh.read().split(), list("ABCDE"))
        self.assertEqual(sb.run("load").json["check_queue"], {"slots": 1, "held": 0, "waiting": 0})

    def test_a_waiting_run_says_so_and_names_what_holds_the_places(self):
        sb = sandbox(self, **JOB)
        a, b = Holder(self, sb, "a"), Holder(self, sb, "b")
        waiter = start(sb, "true")
        until(lambda: tickets(sb) == 1, "the waiter to queue")
        time.sleep(0.4)   # its first look prints the lines
        a.release()
        status, answer, stderr = finish(waiter)
        b.release()
        self.assertEqual(status, 0, stderr)
        self.assertRegex(stderr, r"waiting for one of 2 places in the check queue \(0 ahead in line\)")
        self.assertRegex(stderr, r"place \d: pid \d+, since [\d:]+, merge in %s" % sb.repo)
        self.assertIn(answer["queue"]["place"], (1, 2))

    def test_a_run_killed_outright_frees_its_place(self):
        sb = sandbox(self, **dict(JOB, **{"machines.list.0.check_slots": 1}))
        started = os.path.join(sb.dir, "held")
        holder = start(sb, 'touch "%s"; sleep 30' % started)
        until(lambda: os.path.exists(started), "the holder to start")
        os.killpg(holder.pid, signal.SIGKILL)   # the run and its command
        holder.communicate()
        status, answer, stderr = finish(start(sb, "true"))
        self.assertEqual(status, 0)
        self.assertNotIn("waiting", stderr)
        self.assertEqual(answer["queue"], {"place": 1, "waited_s": 0, "note": None})

    def test_a_process_the_command_leaves_running_keeps_neither_the_place_nor_the_run(self):
        sb = sandbox(self, **dict(JOB, **{"machines.list.0.check_slots": 1}))
        pid_file = os.path.join(sb.dir, "orphan")
        # An orphan, as an abandoned test runner is: it outlives its command and keeps its output open.
        status, _answer, stderr = finish(start(sb, 'sleep 20 & echo $! > "%s"' % pid_file))
        self.assertEqual(status, 0, stderr)
        with open(pid_file) as fh:
            orphan = int(fh.read())
        try:
            os.kill(orphan, 0)   # still alive
            status, _answer, stderr = finish(start(sb, "true"))
            self.assertEqual(status, 0)
            self.assertNotIn("waiting", stderr)
        finally:
            os.kill(orphan, signal.SIGKILL)

    def test_inside_a_place_or_with_the_queue_off_a_run_starts_at_once(self):
        sb = sandbox(self, **dict(JOB, **{"machines.list.0.check_slots": 1}))
        Holder(self, sb)
        # Checks started by a run that holds a place are part of that place's work.
        status, answer, stderr = finish(start(sb, "true", ZUUBA_CHECK_SLOT="1"))
        self.assertEqual((status, answer["queue"]["place"]), (0, None))
        self.assertRegex(answer["queue"]["note"], "inside a run that holds a place")
        self.assertNotIn("waiting", stderr)
        off = sandbox(self, **dict(JOB, **{"machines.list.0.check_slots": 0}))
        status, answer, stderr = finish(start(off, "true"))
        self.assertEqual((status, answer["queue"]["place"]), (0, None))
        self.assertFalse(os.path.exists(os.path.join(off.dir, "slots")))

    def test_the_command_is_told_which_place_it_holds(self):
        sb = sandbox(self, **JOB)
        seen = os.path.join(sb.dir, "seen")
        finish(start(sb, 'echo "$ZUUBA_CHECK_SLOT" > "%s"' % seen))
        with open(seen) as fh:
            self.assertEqual(fh.read().strip(), "1")
        # Set even when it ran without a place, so nothing it starts queues again.
        finish(start(sb, 'echo "$ZUUBA_CHECK_SLOT" > "%s"' % seen, ZUUBA_CHECK_SLOT_DIR="/dev/null/slots"))
        with open(seen) as fh:
            self.assertEqual(fh.read().strip(), "unqueued")

    def test_a_wait_past_the_limit_runs_anyway_and_says_so(self):
        sb = sandbox(self, **dict(JOB, **{"machines.list.0.check_slots": 1}))
        holder = Holder(self, sb)
        ran = os.path.join(sb.dir, "ran")
        status, answer, stderr = finish(start(sb, 'touch "%s"' % ran, ZUUBA_CHECK_WAIT_S="1"))
        ran_while_held = os.path.exists(ran) and holder.proc.poll() is None
        holder.release()
        self.assertEqual(status, 0, stderr)
        self.assertTrue(ran_while_held, "it waited for the holder instead of giving up")
        self.assertEqual(answer["queue"]["place"], None)
        self.assertRegex(answer["queue"]["note"], "waited 1s for a place in the queue: ran anyway")
        self.assertIn("ran anyway", stderr)

    def test_a_broken_queue_never_stops_a_run(self):
        sb = sandbox(self, **JOB)
        status, answer, stderr = finish(start(sb, "exit 0", ZUUBA_CHECK_SLOT_DIR="/dev/null/slots"))
        self.assertEqual(status, 0)
        self.assertRegex(answer["queue"]["note"], "the queue could not be used .*ran without a place")
        self.assertIn("ran without a place", stderr)

    def test_a_machine_that_has_not_said_which_it_is_runs_without_a_queue(self):
        sb = sandbox(self, **LOGGED)
        os.unlink(os.path.join(sb.home, "machine.json"))
        r = sb.run("checks", "merge")
        self.assertEqual((r.status, r.json["passed"], r.json["queue"]["place"]), (0, True, None))


class Run(unittest.TestCase):
    def test_each_moment_runs_the_profiles_command_for_it_in_the_tree_it_was_asked_from(self):
        sb = sandbox(self, **{"code_home.checks.command": "echo merge in $(pwd) for {tree} of {checkout}",
                              "code_home.checks.before_review": "echo first",
                              "code_home.checks.release": "echo all"})
        r = sb.run("checks", "merge")
        self.assertEqual(r.status, 0, r)
        self.assertEqual((r.json["kind"], r.json["ran"], r.json["passed"], r.json["exit_status"]), ("merge", True, True, 0))
        self.assertEqual(r.json["output"], "merge in %s for %s of %s" % (sb.repo, sb.repo, sb.repo))
        self.assertIn("merge in", r.stderr)                 # shown as it runs, for whoever watches
        with open(r.json["log"]) as fh:
            self.assertIn("merge in", fh.read())            # and kept, whole
        self.assertEqual(sb.run("checks", "before-review").json["output"], "first")
        self.assertEqual(sb.run("checks", "release").json["output"], "all")
        self.assertEqual(sb.run("checks", "sometimes").status, 2)

        # A worktree is checked where it is; --tree names one from anywhere.
        wt = os.path.join(sb.dir, "wt")
        git(sb.repo, "worktree", "add", "-q", "--detach", wt, "HEAD")
        there = sb.run("checks", "merge", "--tree", wt).json
        self.assertEqual((there["tree"], there["output"]), (wt, "merge in %s for %s of %s" % (wt, wt, sb.repo)))
        self.assertEqual(sb.run("checks", "merge", "--tree", os.path.dirname(sb.dir)).status, 2)

    def test_a_moment_the_profile_leaves_out_runs_the_one_command(self):
        sb = sandbox(self, **{"code_home.checks.command": "echo the-one", "code_home.checks.before_review": None,
                              "code_home.checks.release": None})
        self.assertEqual(sb.run("checks", "release").json["output"], "the-one")
        self.assertEqual(sb.run("checks", "before-review", "--force").json["output"], "the-one")

    def test_red_checks_exit_3_with_what_they_said(self):
        sb = sandbox(self, **{"code_home.checks.command": "echo 'cart.py:12: undefined name'; exit 7"})
        r = sb.run("checks", "merge")
        self.assertEqual(r.status, 3, r)
        self.assertEqual((r.json["passed"], r.json["exit_status"], r.json["output"]), (False, 7, "cart.py:12: undefined name"))


class OneRunPerState(unittest.TestCase):
    def test_a_repeat_on_the_same_state_is_not_run_and_the_answer_on_record_comes_back(self):
        sb = sandbox(self, **LOGGED)
        first = sb.run("checks", "merge")
        self.assertEqual((first.status, first.json["ran"], first.json["recorded"]), (0, True, True))
        again = sb.run("checks", "merge")
        self.assertEqual(again.status, 0, again)             # it passed: that is still the answer
        self.assertEqual((again.json["ran"], again.json["repeat"], again.json["passed"], again.json["covered_by"]),
                         (False, True, True, "merge"))
        self.assertRegex(again.json["why"], "already answered for this exact state of the code.*it passed")
        self.assertEqual(again.json["log"], first.json["log"])
        self.assertEqual(runs(sb), ["merge"])

    def test_a_red_answer_on_record_stays_red_until_the_code_changes(self):
        sb = sandbox(self, **LOGGED)
        self.assertEqual(sb.run("checks", "merge", CHECK_RC="1").status, 3)
        again = sb.run("checks", "merge")                    # nothing fixed: it would be red again
        self.assertEqual((again.status, again.json["ran"], again.json["passed"]), (3, False, False))
        self.assertRegex(again.json["why"], "it failed")
        with open(os.path.join(sb.repo, "a.py"), "w") as fh:
            fh.write("fixed = True\n")
        fixed = sb.run("checks", "merge")
        self.assertEqual((fixed.status, fixed.json["ran"], fixed.json["passed"]), (0, True, True))

    def test_any_edit_is_a_new_state_committed_or_not_tracked_or_not(self):
        sb = sandbox(self, **LOGGED)
        path = os.path.join(sb.repo, "notes.py")

        def ran():
            return sb.run("checks", "merge").json["ran"]
        self.assertTrue(ran())
        self.assertFalse(ran())
        with open(path, "w") as fh:                          # a new untracked file
            fh.write("one\n")
        self.assertTrue(ran())
        self.assertFalse(ran())
        with open(path, "w") as fh:                          # the same file, new contents
            fh.write("two\n")
        self.assertTrue(ran())
        git(sb.repo, "add", "notes.py")                      # staged
        self.assertTrue(ran())
        with open(os.path.join(sb.repo, ".zuuba", "profile.json"), "a") as fh:
            fh.write("\n")                                   # a tracked file changed
        self.assertTrue(ran())
        with open(os.path.join(sb.repo, ".zuuba", "profile.json"), "a") as fh:
            fh.write("\n")                                   # and changed again: contents, not names
        self.assertTrue(ran())
        git(sb.repo, "commit", "-q", "-am", "notes")         # committed
        self.assertTrue(ran())
        self.assertFalse(ran())

    def test_another_tree_on_the_same_commit_is_its_own_state(self):
        sb = sandbox(self, **LOGGED)
        wt = os.path.join(sb.dir, "wt")
        git(sb.repo, "worktree", "add", "-q", "--detach", wt, "HEAD")
        self.assertTrue(sb.run("checks", "merge").json["ran"])
        self.assertTrue(sb.run("checks", "merge", "--tree", wt).json["ran"])
        self.assertFalse(sb.run("checks", "merge", "--tree", wt).json["ran"])

    def test_the_run_before_the_first_review_also_answers_for_the_merge_run_and_not_the_other_way(self):
        sb = sandbox(self, **LOGGED)
        self.assertTrue(sb.run("checks", "merge").json["ran"])
        # The merge run is the narrower one: it does not use up the run before review, nor the release's.
        self.assertTrue(sb.run("checks", "before-review").json["ran"])
        self.assertTrue(sb.run("checks", "release").json["ran"])
        self.assertEqual(runs(sb), ["merge", "before-review", "release"])

        fresh = sandbox(self, **LOGGED)
        self.assertEqual(fresh.run("checks", "before-review", CHECK_RC="1").status, 3)
        # A clean first review leaves the tree as that run saw it: its answer is the merge step's, red or green.
        covered = fresh.run("checks", "merge")
        self.assertEqual((covered.status, covered.json["ran"], covered.json["covered_by"], covered.json["passed"]),
                         (3, False, "before-review", False))
        self.assertTrue(fresh.run("checks", "release").json["ran"])     # the release run is its own
        self.assertEqual(runs(fresh), ["before-review", "release"])

    def test_moments_that_run_the_same_command_answer_for_each_other(self):
        sb = sandbox(self, **{"code_home.checks.command": "echo merge >> {checkout}/../runs.log",
                              "code_home.checks.before_review": None, "code_home.checks.release": None})
        self.assertTrue(sb.run("checks", "merge").json["ran"])
        for kind in ("before-review", "release"):
            r = sb.run("checks", kind).json
            self.assertEqual((r["ran"], r["covered_by"]), (False, "merge"), kind)
        self.assertEqual(runs(sb), ["merge"])

    def test_a_forced_run_always_runs_and_is_never_recorded(self):
        sb = sandbox(self, **LOGGED)
        forced = sb.run("checks", "merge", "--force")
        self.assertEqual((forced.json["ran"], forced.json["forced"], forced.json["recorded"]), (True, True, False))
        # It did not use up the real run: a run the user asked for by name is a courtesy, not the answer.
        real = sb.run("checks", "merge")
        self.assertEqual((real.json["ran"], real.json["recorded"]), (True, True))
        self.assertTrue(sb.run("checks", "merge", "--force").json["ran"])
        self.assertEqual(runs(sb), ["merge", "merge", "merge"])

    def test_a_run_that_gave_no_answer_is_not_recorded_so_trying_again_needs_no_leave(self):
        sb = sandbox(self, **{"code_home.checks.command": 'sh -c "$CHECK_JOB"'})
        killed = sb.run("checks", "merge", CHECK_JOB="kill -TERM $$")
        self.assertEqual(killed.status, 1, killed)            # no answer: neither green nor red
        self.assertEqual((killed.json["ok"], killed.json["finished"], killed.json["recorded"]), (False, False, False))
        self.assertRegex(killed.json["error"], "gave no answer: a signal ended it .15.")
        missing = sb.run("checks", "merge", CHECK_JOB="exit 127")
        self.assertEqual(missing.status, 1)
        self.assertRegex(missing.json["error"], "could not be started")
        ok = sb.run("checks", "merge", CHECK_JOB="true")
        self.assertEqual((ok.status, ok.json["ran"], ok.json["recorded"]), (0, True, True))

    def test_a_stop_sent_to_the_run_reaches_the_command_and_nothing_is_recorded(self):
        sb = sandbox(self, **{"code_home.checks.command": 'sh -c "$CHECK_JOB"', "machines.list.0.check_slots": 1})
        started = os.path.join(sb.dir, "started")
        proc = subprocess.Popen([sys.executable, k.ZUUBA, "checks", "merge"], cwd=sb.repo,
                                env=dict(sb.env, CHECK_JOB='touch "%s"; while :; do sleep 0.05; done' % started),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        until(lambda: os.path.exists(started), "the command to start")
        proc.terminate()                                      # the run alone, not its command
        status, answer, _stderr = finish(proc)
        self.assertEqual((status, answer["finished"]), (1, False))
        after = sb.run("checks", "merge", CHECK_JOB="true")   # the place is free and the run is still owed
        self.assertEqual((after.json["ran"], after.json["queue"]["place"]), (True, 1))

    def test_the_state_recorded_is_the_one_the_run_left_behind(self):
        # Checks that write a report into the tree must not make every repeat look new.
        sb = sandbox(self, **{"code_home.checks.command": "echo merge >> {checkout}/../runs.log; echo ok > report.txt"})
        self.assertTrue(sb.run("checks", "merge").json["ran"])
        self.assertFalse(sb.run("checks", "merge").json["ran"])
        self.assertEqual(runs(sb), ["merge"])

    def test_where_git_cannot_say_what_the_state_is_the_checks_run_and_nothing_is_recorded(self):
        sb = sandbox(self, **LOGGED)
        empty = os.path.join(sb.dir, "empty")
        os.makedirs(empty)
        git(empty, "init", "-q")                              # a tree with no commit yet
        k.write_profile(empty, k.profile(**LOGGED))
        for _ in range(2):
            r = sb.run("--checkout", empty, "checks", "merge", "--tree", empty, ZUUBA_HOME=os.path.join(sb.dir, "h2"))
            self.assertEqual((r.status, r.json["ran"], r.json["recorded"]), (0, True, False), r)


if __name__ == "__main__":
    unittest.main()
