"""The engine's contract, apart from failover (test_failover.py).

A worker is never started on a machine at capacity, under a name already live
or past the budget; a stopped worker resumes under its recorded session; a
waiting session's open question is read through the AI tool driver; usage
counts each response once, inside the window, ranked; the merge batch holds
exactly the open, ready, main-based PRs that merge cleanly, starts from the
main branch every time, and reports the profile's guards; a PR that moved
since its batch is not landable; every setting comes from the profile in
force, which is the main branch's copy.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import datetime as dt
import json
import os
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import context  # noqa: E402
import testkit as k  # noqa: E402
from testkit import sandbox, session  # noqa: E402


def now_iso(hours_ago=0):
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours_ago)).isoformat()


def asst(content):
    return {"type": "assistant", "message": {"content": content}}


def user(content):
    return {"type": "user", "message": {"content": content}}


def said(uuid, text):
    return {"type": "assistant", "uuid": uuid, "message": {"content": [{"type": "text", "text": text}]}}


def spend(sid, rid, m, ts=None):
    """One response worth exactly `m` million input-equivalent tokens: output weighs 5."""
    return {"type": "assistant", "sessionId": sid, "timestamp": ts or now_iso(), "requestId": "r-" + rid,
            "message": {"id": rid, "model": "m1", "usage": {"input_tokens": 0, "cache_read_input_tokens": 0,
                                                            "cache_creation_input_tokens": 0,
                                                            "output_tokens": int(m * 200_000)}}}


class Load(unittest.TestCase):
    def test_counts_only_this_projects_workers_and_says_no_at_the_cap(self):
        sb = sandbox(self, [session("demo-w-1-a"), session("demo-w-2-b", waitingFor="input needed"),
                            session("demo-43"), session("other-w-9-z"), session("demo-w-3-c", status="exited")])
        r = sb.run("load")
        self.assertEqual(r.status, 0, r)
        self.assertEqual([w["name"] for w in r.json["workers"]], ["demo-w-1-a", "demo-w-2-b"])
        self.assertEqual(r.json["needs_input"], ["demo-w-2-b"])
        self.assertTrue(r.json["can_dispatch"])
        self.assertEqual(r.json["machine"], "maca")

        sb.set(**{"machines.list.0.max_workers": 2})
        full = sb.run("load")
        self.assertFalse(full.json["can_dispatch"])
        self.assertRegex(" ".join(full.json["why_not"]), "2 of 2 workers")

    def test_each_machine_reads_its_own_entry(self):
        sb = sandbox(self, [session("demo-w-1-a")], **{"machines.list.1.max_workers": 1})
        self.assertTrue(sb.run("load").json["can_dispatch"])
        sb.is_machine("macb")
        r = sb.run("load")
        self.assertEqual((r.json["machine"], r.json["can_dispatch"], r.json["max_workers"]), ("macb", False, 1))

    def test_says_no_when_free_memory_is_under_the_floor(self):
        sb = sandbox(self)
        r = sb.run("load", ZUUBA_TEST_FREE_MEM="9")
        self.assertFalse(r.json["can_dispatch"])
        self.assertRegex(" ".join(r.json["why_not"]), "free memory 9%")

    def test_reads_the_check_queue_slots_that_are_held(self):
        sb = sandbox(self)
        slots = os.path.join(sb.dir, "slots")
        os.makedirs(slots)
        holder = subprocess.Popen([sys.executable, "-c", "\n".join([
            "import fcntl, os, sys, time",
            "fds = [os.open(p, os.O_RDWR | os.O_CREAT) for p in sys.argv[1:]]",
            "[fcntl.flock(f, fcntl.LOCK_EX) for f in fds]",
            "print('held', flush=True)",
            "time.sleep(15)"]), os.path.join(slots, "slot-1"), os.path.join(slots, "slot-2")], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            self.assertEqual(sb.run("load").json["check_queue"], {"slots": 2, "held": 2, "waiting": 0})
        finally:
            holder.kill()
            holder.wait()
            holder.stdout.close()


class Spawn(unittest.TestCase):
    def test_starts_a_background_worker_copies_its_brief_and_records_its_session(self):
        sb = sandbox(self)
        r = sb.run("spawn", "demo-w-12-fix-cart", "--brief", sb.brief(), "--cwd", sb.dir)
        self.assertEqual(r.status, 0, r)
        self.assertTrue(r.json["spawned"])
        call = sb.bg_calls()[0]
        # The model and effort are the profile's for a building job.
        self.assertEqual(call[:9], ["--bg", "--name", "demo-w-12-fix-cart", "--permission-mode", "auto",
                                    "--model", "opus", "--effort", "high"])
        self.assertRegex(call[-1], r"Read your brief at .*demo-w-12-fix-cart\.md")
        # It is told its own job and size, for the helpers it starts.
        self.assertIn("started for the build job at size standard.", call[-1])
        self.assertEqual(call[-2], "--")
        with open(r.json["brief"]) as fh:
            self.assertEqual(fh.read(), "do the thing\n")
        entry = sb.state("workers.json")["demo-w-12-fix-cart"]
        self.assertEqual(entry["session_id"], "sess-demo-w-12-fix-cart")
        # What it started on is kept, for a resume.
        self.assertEqual((entry["job"], entry["model"], entry["effort"], entry["advisor"]), ("build", "opus", "high", None))

    def test_the_job_picks_the_model_from_the_profile(self):
        sb = sandbox(self)
        sb.run("spawn", "demo-w-1-triage", "--brief", sb.brief(), "--job", "log_reading")
        sb.run("spawn", "demo-w-2-look", "--brief", sb.brief(), "--job", "research")
        a, b = sb.bg_calls()
        self.assertEqual(a[5:9], ["--model", "haiku", "--effort", "medium"])
        self.assertEqual(b[5:9], ["--model", "opus", "--effort", "high"])
        # A job that is not building has no size to be told.
        self.assertIn("started for the log_reading job. Read", a[-1])
        # A job the profile leaves out falls back: research to build.
        sb.set(**{"ai_tool.jobs.research": None, "ai_tool.jobs.build": {"model": "big"}})
        sb.run("spawn", "demo-w-3-look", "--brief", sb.brief(), "--job", "research")
        self.assertEqual(sb.bg_calls()[2][5:8], ["--model", "big", "--"])

    def test_the_size_of_a_building_task_picks_a_lighter_or_a_heavier_model(self):
        sb = sandbox(self, **{"ai_tool.jobs.build_small": {"model": "small", "advisor": "big"},
                              "ai_tool.jobs.build_hard": {"model": "big", "effort": "max"}})
        small = sb.run("spawn", "demo-w-1-typo", "--brief", sb.brief(), "--size", "small")
        self.assertEqual((small.json["job"], small.json["model"], small.json["advisor"]), ("build_small", "small", "big"))
        hard = sb.run("spawn", "demo-w-2-auth", "--brief", sb.brief(), "--size", "hard")
        self.assertEqual((hard.json["model"], hard.json["effort"]), ("big", "max"))
        a, b = sb.bg_calls()
        self.assertEqual(a[5:9], ["--model", "small", "--advisor", "big"])   # consults the stronger model
        self.assertEqual(b[5:9], ["--model", "big", "--effort", "max"])
        self.assertNotIn("--advisor", b)
        self.assertIn("started for the build job at size hard.", b[-1])
        # A size the profile does not price falls back to the ordinary building model.
        sb = sandbox(self)
        plain = sb.run("spawn", "demo-w-3-copy", "--brief", sb.brief(), "--size", "small")
        self.assertEqual((plain.json["job"], plain.json["model"]), ("build_small", "opus"))
        # Only building is sized.
        self.assertEqual(sb.run("spawn", "demo-w-4-x", "--brief", sb.brief(), "--job", "research", "--size", "hard").status, 2)

    def test_refuses_a_duplicate_live_name_a_full_machine_and_a_malformed_name(self):
        sb = sandbox(self, [session("demo-w-1-a")], **{"machines.list.0.max_workers": 1})
        dup = sb.run("spawn", "demo-w-1-a", "--brief", sb.brief())
        self.assertFalse(dup.json["spawned"])
        self.assertRegex(dup.json["error"], "already named demo-w-1-a")

        full = sb.run("spawn", "demo-w-2-b", "--brief", sb.brief())
        self.assertFalse(full.json["spawned"])
        self.assertRegex(full.json["error"], "at capacity")

        for bad in ("Fix Cart", "w-2-b", "other-w-2-b"):
            self.assertEqual(sb.run("spawn", bad, "--brief", sb.brief()).status, 2, bad)
        self.assertEqual(len(sb.bg_calls()), 0)

        forced = sb.run("spawn", "demo-w-2-b", "--brief", sb.brief(), "--force")
        self.assertTrue(forced.json["spawned"])
        self.assertEqual(len(sb.bg_calls()), 1)

    def test_a_worker_whose_session_never_shows_up_is_a_failure(self):
        sb = sandbox(self)
        r = sb.run("spawn", "demo-w-3-ghost", "--brief", sb.brief(), STUB_UNLISTED="1")
        self.assertFalse(r.json["ok"])
        self.assertIsNone(r.json["session_id"])
        self.assertRegex(r.json["error"], "session id never appeared")

    def test_resume_continues_a_stopped_worker_and_leaves_a_running_one_alone(self):
        sb = sandbox(self)
        sb.run("spawn", "demo-w-5-x", "--brief", sb.brief())
        running = sb.run("resume", "demo-w-5-x", "--message", "LANDED")
        self.assertFalse(running.json["resumed"])
        self.assertRegex(running.json["error"], "still running")

        sb.set_sessions([session("demo-w-5-x", status="exited")])
        r = sb.run("resume", "demo-w-5-x", "--message", "LANDED")
        self.assertTrue(r.json["resumed"], r)
        call = sb.bg_calls()[-1]
        self.assertEqual(call[call.index("--resume") + 1], "sess-demo-w-5-x")
        self.assertEqual(call[-2:], ["--", "LANDED"])
        # It carries on with the model and effort it was started on.
        self.assertEqual(call[call.index("--model") + 1:call.index("--model") + 4], ["opus", "--effort", "high"])
        self.assertNotIn("--advisor", call)

        self.assertFalse(sb.run("resume", "demo-w-9-never", "--message", "x").json["resumed"])

    def test_a_resumed_worker_keeps_its_size_and_an_advisor_and_an_old_record_names_nothing(self):
        sb = sandbox(self, **{"ai_tool.jobs.build_small": {"model": "small", "advisor": "big"},
                              "ai_tool.jobs.build_hard": {"model": "big", "effort": "max"}})
        sb.run("spawn", "demo-w-6-typo", "--brief", sb.brief(), "--size", "small")
        sb.run("spawn", "demo-w-7-auth", "--brief", sb.brief(), "--size", "hard")
        # The profile changes while they are stopped: each still carries on as it was started.
        sb.set(**{"ai_tool.jobs.build_hard": {"model": "other", "effort": "low"}})
        sb.set_sessions([session("demo-w-6-typo", status="exited"), session("demo-w-7-auth", status="exited")])
        sb.run("resume", "demo-w-6-typo", "--message", "LANDED")
        sb.run("resume", "demo-w-7-auth", "--message", "LANDED")
        small, hard = sb.bg_calls()[-2:]
        self.assertEqual(small[small.index("--model"):-2], ["--model", "small", "--advisor", "big"])
        self.assertEqual(hard[hard.index("--model"):-2], ["--model", "big", "--effort", "max"])
        # A worker recorded before its settings were kept resumes as it always did.
        registry = sb.state("workers.json")
        for field in ("job", "model", "effort", "advisor"):
            registry["demo-w-6-typo"].pop(field)
        with open(os.path.join(sb.home, "workers.json"), "w") as fh:
            json.dump(registry, fh)
        sb.set_sessions([session("demo-w-6-typo", status="exited")])
        self.assertTrue(sb.run("resume", "demo-w-6-typo", "--message", "LANDED").json["resumed"])
        old = sb.bg_calls()[-1]
        self.assertFalse({"--model", "--effort", "--advisor"} & set(old))


class Pending(unittest.TestCase):
    def test_reports_an_unanswered_question_dialog_else_the_last_thing_said(self):
        sb = sandbox(self)
        sb.set_sessions([
            session("demo-w-1-a", sessionId="s1", status="waiting", waitingFor="input needed"),
            session("mine-9", sessionId="s2", status="waiting", waitingFor="input needed", kind="interactive", cwd=sb.repo),
            session("demo-w-3-busy", sessionId="s3"),
        ])
        sb.transcript("s1", [
            asst([{"type": "text", "text": "Two ways to do this."}]),
            asst([{"type": "tool_use", "id": "t1", "name": "AskUserQuestion", "input": {"questions": [{"question": "Which?"}]}}]),
        ])
        sb.transcript("s2", [
            asst([{"type": "tool_use", "id": "t2", "name": "AskUserQuestion", "input": {"questions": [{"question": "Old?"}]}}]),
            user([{"type": "tool_result", "tool_use_id": "t2", "content": "A"}]),
            asst([{"type": "text", "text": "Which file should I keep?"}]),
        ])
        r = sb.run("pending")
        self.assertEqual(r.status, 0, r)
        by = {w["name"]: w for w in r.json["waiting"]}
        self.assertEqual(sorted(by), ["demo-w-1-a", "mine-9"])
        self.assertEqual(by["demo-w-1-a"]["ask"]["kind"], "question_dialog")
        self.assertEqual(by["demo-w-1-a"]["ask"]["questions"][0]["question"], "Which?")
        self.assertTrue(by["demo-w-1-a"]["worker"])
        self.assertEqual(by["mine-9"]["ask"], {"kind": "last_message", "text": "Which file should I keep?"})
        self.assertFalse(by["mine-9"]["worker"])

    def test_only_sessions_in_this_project_are_read(self):
        sb = sandbox(self)
        elsewhere = k.tmp(self, "zuuba-other-")
        inside = os.path.join(sb.repo, "src")
        os.makedirs(inside)
        wait = dict(status="waiting", waitingFor="input needed", kind="interactive")
        sb.set_sessions([session("in-the-checkout", sessionId="a", cwd=inside, **wait),
                         session("another-project", sessionId="b", cwd=elsewhere, **wait),
                         session("zuuba-other", sessionId="c", cwd=elsewhere, **wait),
                         session("no-folder-known", sessionId="d", **wait)])
        self.assertEqual([w["name"] for w in sb.run("pending").json["waiting"]], ["in-the-checkout"])

    def test_a_session_that_went_idle_with_a_new_final_message_is_reported_once(self):
        sb = sandbox(self)
        sb.set_sessions([
            session("mine-9c", sessionId="s9", status="idle", kind="interactive", cwd=sb.repo),
            session("zuuba-demo", sessionId="sz", status="idle"),
            session("zuuba-demo-relay-macb", sessionId="sh", status="idle"),
            session("mine-busy", sessionId="sw", status="working", kind="interactive", cwd=sb.repo),
        ])
        sb.transcript("s9", [said("u1", "Working on it."), said("u2", "**Done** shipped.\n**Follow-ups** add a test for the empty state.")])
        sb.transcript("sz", [said("z1", "the manager talking to itself")])
        sb.transcript("sh", [said("h1", "relay report")])
        sb.transcript("sw", [said("w1", "Halfway through the refactor.")])  # still working: not finished
        first = sb.run("pending")
        self.assertEqual(first.status, 0, first)
        self.assertEqual([w["name"] for w in first.json["waiting"]], ["mine-9c"])
        self.assertEqual(first.json["waiting"][0]["ask"]["kind"], "finished")
        self.assertRegex(first.json["waiting"][0]["ask"]["text"], r"(?s)Follow-ups.*empty state")
        self.assertEqual(sb.run("pending").json["waiting"], [])  # already reported
        sb.transcript("s9", [said("u3", "Which option do you want, A or B?")])
        self.assertEqual(sb.run("pending").json["waiting"][0]["ask"]["text"], "Which option do you want, A or B?")

    def test_peek_reports_without_marking_seen_and_ack_marks_one(self):
        sb = sandbox(self)
        sb.set_sessions([session("mine-b1", sessionId="b1", status="idle", kind="interactive", cwd=sb.repo)])
        sb.transcript("b1", [said("k1", "Follow-ups: one.")])
        peek = sb.run("pending", "--peek").json["waiting"]
        self.assertEqual([(w["session_id"], w["key"]) for w in peek], [("b1", "k1")])
        self.assertEqual(len(sb.run("pending", "--peek").json["waiting"]), 1)  # still there
        self.assertEqual(sb.run("pending", "--ack", "b1=k1").json["acked"], 1)
        self.assertEqual(sb.run("pending", "--peek").json["waiting"], [])

    def test_new_reports_each_waiting_session_once_and_marks_nothing_seen(self):
        sb = sandbox(self)
        waiting = session("demo-w-5-q", sessionId="q5", status="waiting", waitingFor="input needed")
        sb.set_sessions([waiting, session("mine-b2", sessionId="b2", status="idle", kind="interactive", cwd=sb.repo)])
        sb.transcript("q5", [asst([{"type": "tool_use", "id": "t5", "name": "AskUserQuestion",
                                    "input": {"questions": [{"question": "Which?"}]}}])])
        sb.transcript("b2", [said("k1", "Follow-ups: one.")])
        first = sb.run("pending", "--peek", "--new")
        self.assertEqual(first.status, 0, first)
        self.assertEqual(sorted(w["name"] for w in first.json["waiting"]), ["demo-w-5-q", "mine-b2"])
        self.assertEqual(sb.run("pending", "--peek", "--new").json["waiting"], [])  # already sent
        self.assertEqual(len(sb.run("pending", "--peek").json["waiting"]), 2)  # the manager's poll still sees both
        sb.transcript("b2", [said("k2", "Which option, A or B?")])
        self.assertEqual([w["name"] for w in sb.run("pending", "--peek", "--new").json["waiting"]], ["mine-b2"])
        # Answered, then asking the same again: sent again.
        sb.set_sessions([session("demo-w-5-q", sessionId="q5"), session("mine-b2", sessionId="b2", status="idle",
                                                                          kind="interactive", cwd=sb.repo)])
        self.assertEqual(sb.run("pending", "--peek", "--new").json["waiting"], [])
        sb.set_sessions([waiting])
        self.assertEqual([w["name"] for w in sb.run("pending", "--peek", "--new").json["waiting"]], ["demo-w-5-q"])

    def test_new_tells_the_same_question_asked_again_apart(self):
        sb = sandbox(self, [session("demo-w-6-m", sessionId="m6", status="waiting", waitingFor="input needed")])

        def ask(call):
            return asst([{"type": "tool_use", "id": call, "name": "AskUserQuestion",
                          "input": {"questions": [{"question": "Run the migration now?"}]}}])
        sb.transcript("m6", [ask("t1")])
        self.assertEqual(len(sb.run("pending", "--peek", "--new").json["waiting"]), 1)
        # Answered "not yet", and asked again before the relay's next wake.
        sb.transcript("m6", [ask("t1"), user([{"type": "tool_result", "tool_use_id": "t1", "content": "Not yet"}]), ask("t2")])
        self.assertEqual(len(sb.run("pending", "--peek", "--new").json["waiting"]), 1)

    def test_new_tracks_sessions_by_id_not_by_name(self):
        sb = sandbox(self)
        wait = dict(status="waiting", waitingFor="input needed", kind="interactive", cwd=sb.repo)
        sb.set_sessions([session("proj-4b", sessionId="a", **wait), session("proj-4b", sessionId="b", **wait)])
        sb.transcript("a", [said("a1", "Keep the old file?")])
        sb.transcript("b", [said("b1", "Which branch?")])
        self.assertEqual(len(sb.run("pending", "--peek", "--new").json["waiting"]), 2)
        self.assertEqual(sb.run("pending", "--peek", "--new").json["waiting"], [])  # neither again
        # The same name, a new session, the same question: still new.
        sb.set_sessions([session("proj-4b", sessionId="c", **wait)])
        sb.transcript("c", [said("c1", "Keep the old file?")])
        self.assertEqual([w["session_id"] for w in sb.run("pending", "--peek", "--new").json["waiting"]], ["c"])

    def test_new_with_no_transcript_goes_by_what_the_session_waits_for(self):
        sb = sandbox(self, [session("demo-w-7-n", sessionId="n7", status="waiting", waitingFor="permission")])
        self.assertEqual(len(sb.run("pending", "--peek", "--new").json["waiting"]), 1)
        sb.set_sessions([session("demo-w-7-n", sessionId="n7", status="waiting", waitingFor="input needed")])
        self.assertEqual(len(sb.run("pending", "--peek", "--new").json["waiting"]), 1)

    def test_new_without_peek_is_refused(self):
        r = sandbox(self).run("pending", "--new")
        self.assertEqual(r.status, 2, r)
        self.assertRegex(r.json["error"], "--peek")

    def test_a_final_message_with_no_id_is_keyed_by_its_text(self):
        sb = sandbox(self)
        sb.set_sessions([session("mine-n", sessionId="n1", status="idle", kind="interactive", cwd=sb.repo)])
        sb.transcript("n1", [asst([{"type": "text", "text": "No id here."}])])
        self.assertEqual(len(sb.run("pending").json["waiting"]), 1)
        self.assertEqual(len(sb.run("pending").json["waiting"]), 0)

    def test_a_tool_call_left_without_a_result_is_a_permission_prompt(self):
        sb = sandbox(self, [session("demo-w-4-p", sessionId="s4", status="waiting", waitingFor="permission")])
        sb.transcript("s4", [
            asst([{"type": "text", "text": "Pushing now."}]),
            asst([{"type": "tool_use", "id": "t9", "name": "Bash", "input": {"command": "git push origin HEAD"}}]),
        ])
        self.assertEqual(sb.run("pending").json["waiting"][0]["ask"],
                         {"kind": "permission_prompt", "tool": "Bash", "detail": "git push origin HEAD", "call_id": "t9"})

    def test_a_blocked_call_inside_a_parallel_batch_is_a_permission_prompt(self):
        sb = sandbox(self, [session("demo-w-8-p", sessionId="s8", status="waiting", waitingFor="permission")])
        sb.transcript("s8", [
            asst([{"type": "tool_use", "id": "x1", "name": "Bash", "input": {"command": "rm -rf build"}},
                  {"type": "tool_use", "id": "x2", "name": "Read", "input": {"file_path": "/tmp/a"}}]),
            user([{"type": "tool_result", "tool_use_id": "x2", "content": "ok"}]),
        ])
        self.assertEqual(sb.run("pending").json["waiting"][0]["ask"],
                         {"kind": "permission_prompt", "tool": "Bash", "detail": "rm -rf build", "call_id": "x1"})


class Spend(unittest.TestCase):
    def test_usage_counts_each_response_once_inside_the_window_ranked(self):
        sb = sandbox(self, [session("demo-w-1-a", sessionId="big")])

        def row(sid, rid, out, ts=None):
            return {"type": "assistant", "sessionId": sid, "timestamp": ts or now_iso(), "requestId": "r-" + rid,
                    "message": {"id": rid, "model": "m1", "usage": {"input_tokens": 1, "cache_creation_input_tokens": 0,
                                                                    "cache_read_input_tokens": 10, "output_tokens": out}}}
        sb.transcript("big", [row("big", "a", 500), row("big", "a", 500), row("big", "b", 300), row("big", "z", 9999, now_iso(48))])
        sb.transcript("small", [row("small", "c", 20)])
        r = sb.run("usage", "--hours", "24")
        self.assertEqual(r.status, 0, r)
        self.assertEqual(r.json["total"]["output"], 820)
        self.assertEqual(r.json["total"]["calls"], 3)
        self.assertEqual([s["session"] for s in r.json["by_session"]], ["demo-w-1-a", "small"])
        self.assertEqual(r.json["by_model"]["m1"]["output"], 820)

    def test_budget_weighs_token_types_counts_only_zuubas_sessions_and_flags_a_worker(self):
        sb = sandbox(self, [session("demo-w-1-big", sessionId="big"), session("zuuba-demo", sessionId="z"),
                            session("mine-6", sessionId="mine"), session("other-w-1-x", sessionId="theirs")],
                     **{"budget.ai.day": 100, "budget.ai.worker_cap": 35, "budget.ai.worker_warn": 20,
                        "budget.ai.burn_per_hour": 8})
        # The day began 5h ago, whatever the clock says, so a row from 2h ago is
        # inside today and outside the last hour.
        sb.transcript("big", [spend("big", "a", 30, now_iso(2)), spend("big", "b", 10)])
        sb.transcript("z", [{
            "type": "assistant", "sessionId": "z", "timestamp": now_iso(), "requestId": "r-w",
            "message": {"id": "w", "model": "m1", "usage": {
                "input_tokens": 1_000_000, "cache_read_input_tokens": 10_000_000, "cache_creation_input_tokens": 2_000_000,
                "cache_creation": {"ephemeral_1h_input_tokens": 1_000_000}, "output_tokens": 0}}}])
        sb.transcript("mine", [spend("mine", "c", 500)])
        sb.transcript("theirs", [spend("theirs", "d", 500)])
        r = sb.run("budget", ZUUBA_TEST_DAY_START=now_iso(5))
        self.assertEqual(r.status, 0, r)
        by = {s["name"]: s for s in r.json["sessions"]}
        # The user's own session, and another project's worker, are not this budget's.
        self.assertEqual(sorted(by), ["demo-w-1-big", "zuuba-demo"])
        self.assertEqual(by["demo-w-1-big"]["iet_m"], 40)
        self.assertEqual(by["zuuba-demo"]["iet_m"], 1 + 1 + 1 * 1.25 + 2)  # input + cache read + 5m write + 1h write
        self.assertEqual(r.json["over_cap"], ["demo-w-1-big"])
        self.assertEqual(by["demo-w-1-big"]["hour_m"], 10)
        self.assertEqual(r.json["burning"], ["demo-w-1-big"])
        self.assertEqual(r.json["day_used_m"], 45.25)
        self.assertTrue(r.json["dispatch_allowed"])
        self.assertFalse(r.json["warn"])

    def test_a_cache_read_weighs_what_its_model_charges(self):
        # Anthropic's pricing page, 2026-12-07: a cache read is 0.05x input on
        # Opus and Sonnet 5.5, 0.025x on Fable 5.2, and 0.1x on every other model.
        models = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "fable": "claude-fable-5-2",
                  "haiku": "claude-haiku-5-5", "older": "claude-opus-4-1"}
        sb = sandbox(self, [session("demo-w-%d-%s" % (i, name), sessionId=name) for i, name in enumerate(models, 1)],
                     **{"budget.ai.day": 100, "budget.ai.worker_cap": 100})
        for name, model in models.items():
            sb.transcript(name, [{
                "type": "assistant", "sessionId": name, "timestamp": now_iso(), "requestId": "r-" + name,
                "message": {"id": name, "model": model, "usage": {
                    "input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 10_000_000,
                    "output_tokens": 0}}}])
        r = sb.run("budget", ZUUBA_TEST_DAY_START=now_iso(5))
        self.assertEqual(r.status, 0, r)
        got = {s["name"].split("-", 3)[3]: s["iet_m"] for s in r.json["sessions"]}
        self.assertEqual(got, {"opus": 0.5, "sonnet": 0.5, "fable": 0.25, "haiku": 1.0, "older": 1.0})

    def test_past_the_daily_budget_spawn_refuses_even_when_forced(self):
        sb = sandbox(self, [session("demo-w-1-big", sessionId="big")], **{"budget.ai.day": 50, "budget.ai.worker_cap": 50})
        sb.transcript("big", [spend("big", "a", 45)])
        self.assertTrue(sb.run("budget").json["warn"])           # past 80%
        sb.transcript("big", [spend("big", "a", 59)])
        for extra in ((), ("--force",)):
            refused = sb.run("spawn", "demo-w-2-next", "--brief", sb.brief(), *extra)
            self.assertFalse(refused.json["spawned"])
            self.assertRegex(refused.json["error"], "budget is spent")
        self.assertEqual(len(sb.bg_calls()), 0)
        self.assertFalse(sb.run("budget").json["hard_stop"])   # 120%: not yet

        sb.transcript("big", [spend("big", "a", 61)])
        r = sb.run("budget").json
        self.assertEqual((r["dispatch_allowed"], r["hard_stop"]), (False, True))
        sb.set(**{"budget.ai.day": 50, "budget.ai.worker_cap": 50, "budget.ai.hard_stop_percent": 150})
        self.assertFalse(sb.run("budget").json["hard_stop"])

    def test_a_machines_own_lower_cap_is_the_one_that_counts_there(self):
        sb = sandbox(self, [session("demo-w-1-big", sessionId="big")], **{"machines.list.0.ai_day_budget": 20})
        sb.transcript("big", [spend("big", "a", 21)])
        r = sb.run("budget").json
        self.assertEqual((r["day_budget_m"], r["dispatch_allowed"]), (20, False))

    def test_the_manager_counts_toward_the_day_but_is_never_capped_as_a_worker(self):
        sb = sandbox(self, [session("zuuba-demo", sessionId="z")], **{"budget.ai.worker_cap": 35, "budget.ai.worker_warn": 20,
                                                                      "budget.ai.burn_per_hour": 8})
        sb.transcript("z", [spend("z", "a", 60)])
        r = sb.run("budget")
        self.assertEqual(r.json["day_used_m"], 60)
        self.assertEqual((r.json["over_cap"], r.json["burning"]), ([], []))

    def test_a_worker_spawned_again_under_the_same_name_still_owes_its_first_run(self):
        sb = sandbox(self)
        sb.run("spawn", "demo-w-7-again", "--brief", sb.brief())
        sb.transcript("sess-demo-w-7-again", [spend("sess-demo-w-7-again", "a", 30)])
        # It hit its cap and was stopped; the re-spawn gets a new session id.
        sb.set_sessions([])
        again = sb.run("spawn", "demo-w-7-again", "--brief", sb.brief(), STUB_SID="sess-second")
        self.assertEqual(again.json["session_id"], "sess-second")
        self.assertEqual(sb.state("workers.json")["demo-w-7-again"]["sessions"], ["sess-demo-w-7-again", "sess-second"])
        sb.transcript("sess-second", [spend("sess-second", "b", 5)])
        row = next(x for x in sb.run("budget").json["sessions"] if x["name"] == "demo-w-7-again")
        self.assertEqual(row["iet_m"], 35)


class Manager(unittest.TestCase):
    def test_start_switches_the_chat_channel_on_for_the_manager_alone(self):
        sb = sandbox(self)
        s = sb.run("start", "--allow-sleep")
        self.assertTrue(s.json["ok"], s)
        call = sb.bg_calls()[0]
        self.assertEqual(call[:9], ["--bg", "--name", "zuuba-demo", "--permission-mode", "auto",
                                    "--model", "opus", "--effort", "medium"])
        at = call.index("--channels")
        # The prompt sits after --, so --channels cannot swallow it.
        self.assertEqual(call[at:at + 4], ["--channels", "plugin:telegram@claude-plugins-official", "--", "/zuuba run"])
        self.assertEqual(json.loads(call[call.index("--settings") + 1]),
                         {"enabledPlugins": {"telegram@claude-plugins-official": True}})

    def test_start_never_starts_a_second_manager(self):
        sb = sandbox(self, [session("zuuba-demo")])
        r = sb.run("start", "--allow-sleep")
        self.assertTrue(r.json["already_running"])
        self.assertEqual(len(sb.bg_calls()), 0)

        fresh = sandbox(self)
        s = fresh.run("start", "--allow-sleep", "--no-channel")
        self.assertTrue(s.json["started"], s)
        call = fresh.bg_calls()[0]
        self.assertEqual(call[-2:], ["--", "/zuuba run"])
        self.assertEqual(fresh.state("workers.json")["zuuba-demo"]["session_id"], "sess-zuuba-demo")
        self.assertNotIn("--channels", call)

    def test_a_manager_that_never_appears_is_stopped_and_reported(self):
        sb = sandbox(self)
        s = sb.run("start", "--allow-sleep", STUB_UNLISTED="1")
        self.assertFalse(s.json["ok"])
        self.assertRegex(s.json["error"], "no live session named zuuba-demo appeared.*backgrounded")
        self.assertIn(["stop", "abcd1234"], sb.calls(), "the unlisted session is stopped")


class AiToolBinary(unittest.TestCase):
    """With no ZUUBA_CLAUDE, the binary Zuuba runs is the one macOS names in
    its permission prompts: the app bundle reads "Claude Code", the versioned
    file `claude` links to reads as a version number."""

    def bundle(self, kind):
        sb = sandbox(self)
        home = os.path.join(sb.dir, "user")
        app = os.path.join(home, ".local/share/claude/ClaudeCode.app/Contents/MacOS/claude")
        stub = os.path.join(sb.bin, "claude")
        if kind:
            os.makedirs(os.path.dirname(app))
            if kind == "linked":
                os.link(stub, app)
            else:
                with open(stub) as fh:
                    k.write_stub(app, fh.read())
        sb.env.pop("ZUUBA_CLAUDE")
        sb.env["HOME"] = home

        def ran():
            with open(os.path.join(sb.dir, "argv0.log")) as fh:
                return sorted(set(fh.read().split()))
        return sb, app, stub, ran

    def test_runs_from_the_app_bundle_while_it_holds_the_same_binary(self):
        sb, app, _stub, ran = self.bundle("linked")
        self.assertEqual(sb.run("load").status, 0)
        self.assertEqual(ran(), [app])

    def test_falls_back_to_path_when_the_bundle_is_missing_or_stale(self):
        for kind in (None, "stale"):
            sb, _app, stub, ran = self.bundle(kind)
            self.assertEqual(sb.run("load").status, 0, kind)
            self.assertEqual(ran(), [stub], kind)

    def test_the_setting_wins_over_the_app_bundle(self):
        sb, _app, stub, ran = self.bundle("linked")
        self.assertEqual(sb.run("load", ZUUBA_CLAUDE=stub).status, 0)
        self.assertEqual(ran(), [stub])


class Pairing(unittest.TestCase):
    def state(self, sb, access=None):
        d = os.path.join(sb.dir, "telegram")
        os.makedirs(d, exist_ok=True)
        if access is not None:
            with open(os.path.join(d, "access.json"), "w") as fh:
                json.dump(access, fh)
        return d

    def read(self, d):
        with open(os.path.join(d, "access.json")) as fh:
            return json.load(fh)

    def test_a_pending_code_adds_its_sender_and_locks_the_bot_to_those_approved(self):
        sb = sandbox(self)
        ms = int(time.time() * 1000)
        d = self.state(sb, {"dmPolicy": "pairing", "allowFrom": [], "groups": {}, "pending": {
            "a4f91c": {"senderId": "4125", "chatId": "4125", "createdAt": ms, "expiresAt": ms + 3600_000, "replies": 1}}})
        r = sb.run("pair", "A4F91C")
        self.assertTrue(r.json["paired"], r)
        access = self.read(d)
        self.assertEqual((access["allowFrom"], access["pending"], access["dmPolicy"]), (["4125"], {}, "allowlist"))
        with open(os.path.join(d, "approved", "4125")) as fh:
            self.assertEqual(fh.read(), "4125")

    def test_refuses_an_unknown_expired_or_malformed_code_and_changes_nothing(self):
        sb = sandbox(self)
        before = {"dmPolicy": "pairing", "allowFrom": [], "groups": {}, "pending": {
            "b00b00": {"senderId": "9", "chatId": "9", "createdAt": 0, "expiresAt": int(time.time() * 1000) - 1, "replies": 1}}}
        d = self.state(sb, before)
        self.assertRegex(sb.run("pair", "c0ffee").json["error"], "not pending")
        self.assertRegex(sb.run("pair", "b00b00").json["error"], "expired")
        self.assertEqual(sb.run("pair", "nope").status, 2)
        self.assertEqual(self.read(d), before)
        self.assertFalse(os.path.exists(os.path.join(d, "approved")))
        empty = k.tmp(self, "zuuba-tg-")
        self.assertRegex(sb.run("pair", "c0ffee", TELEGRAM_STATE_DIR=empty).json["error"], "message the bot first")


class Profile(unittest.TestCase):
    def test_a_checkout_with_no_valid_profile_answers_nothing(self):
        sb = sandbox(self)
        sb.set(**{"reach.channel": "email"})
        r = sb.run("load")
        self.assertEqual(r.status, 1)
        self.assertRegex(r.json["error"], "profile on the checkout is not valid.*reach.channel")
        os.unlink(os.path.join(sb.repo, ".zuuba", "profile.json"))
        self.assertRegex(sb.run("context").json["error"], "no profile")

    def test_the_last_valid_profile_stays_in_force_and_every_answer_says_so(self):
        sb = sandbox(self)
        self.assertEqual(sb.run("load").json["max_workers"], 3)      # seen once: remembered
        sb.set(**{"machines.list.0.max_workers": "many"})
        r = sb.run("load")
        self.assertEqual((r.status, r.json["max_workers"]), (0, 3))
        self.assertRegex(r.json["profile_problem"], "not valid and is not in force.*max_workers")
        self.assertEqual(sb.run("profile").json["source"], "last valid copy")

    def test_a_machine_that_has_not_said_which_it_is_is_told_to_install(self):
        sb = sandbox(self)
        os.unlink(os.path.join(sb.home, "machine.json"))
        r = sb.run("load")
        self.assertEqual(r.status, 1)
        self.assertRegex(r.json["error"], "run install")
        self.assertEqual(sb.run("context").json["machine"], None)   # still answers what it can

    def test_a_machine_file_for_another_checkout_or_an_unlisted_machine_is_refused(self):
        sb = sandbox(self)
        sb.is_machine("tower")
        self.assertRegex(sb.run("load").json["error"], "tower.*not in the profile")
        other = k.tmp(self, "zuuba-elsewhere-")
        k.git(other, "init", "-q")
        k.write_profile(other, k.profile())
        r = sb.is_machine("maca").run("--checkout", other, "load")
        self.assertRegex(r.json["error"], "says the project is checked out at")

    def test_context_points_the_manager_at_its_tools_guide_and_the_launcher_runs_from_anywhere(self):
        sb = sandbox(self)
        link = os.path.join(sb.bin, "zuuba")
        os.symlink(os.path.join(k.ROOT, "bin", "zuuba"), link)
        p = subprocess.run(["zuuba", "context"], cwd=sb.repo, env=sb.env, capture_output=True, text=True)
        answer = json.loads(p.stdout)
        self.assertEqual(answer["tool_guide"], os.path.join(k.ROOT, "drivers", "claude-code", "guide.md"))
        self.assertTrue(os.path.isfile(answer["tool_guide"]))
        # The rulebooks in force: the shipped default by its full path, the project's own inside its checkout.
        self.assertEqual(answer["rulebooks"], {
            "workflow": os.path.join(k.ROOT, "rulebooks", "workflow.md"),
            "workflow_additions": os.path.join(sb.repo, "docs/workflow-notes.md"),
            "testing": os.path.join(sb.repo, "docs/testing.md"),
            "testing_additions": os.path.join(sb.repo, "docs/test-map.md")})
        self.assertTrue(os.path.isfile(answer["rulebooks"]["workflow"]))
        # Every kind of job, with the profile's fallbacks taken, for whoever starts a helper.
        jobs = answer["jobs"]
        self.assertEqual(set(jobs), set(context.JOBS))
        self.assertEqual(jobs["review"], {"model": "opus", "effort": "xhigh", "advisor": None,
                                          "resolved_driver": "claude-code", "source": "jobs.review"})
        self.assertEqual(jobs["build_hard"], jobs["build"])   # left out of this profile: building's
        self.assertEqual(jobs["fix"], jobs["build"])          # left out of this profile: building's
        self.assertEqual(jobs["relay"], jobs["procedure"])   # unused since decision 0051: left out, the procedure's
        self.assertEqual(answer["stages"], {"on": False, "plan": None, "build": None, "review": None})

    def test_the_project_is_found_from_a_worktree_or_from_its_state_folder(self):
        sb = sandbox(self)
        wt = os.path.join(sb.dir, "wt")
        k.git(sb.repo, "worktree", "add", "-q", "--detach", wt, "HEAD")
        elsewhere = k.tmp(self, "zuuba-cwd-")
        for cwd in (wt, elsewhere):   # elsewhere: only ZUUBA_HOME's machine file says where the project is
            p = subprocess.run([sys.executable, k.ZUUBA, "context"], cwd=cwd, env=sb.env, capture_output=True, text=True)
            self.assertEqual(json.loads(p.stdout)["checkout"], sb.repo, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
