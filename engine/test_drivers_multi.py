"""Codex and Antigravity drivers, multi-tool `zuuba up`, and per-job mixed dispatch.

Every test runs in a temporary HOME with sealed PATH and stand-ins, never
reaching the real home folder or real AI tool binaries.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import datetime as dt
import http.server
import json
import os
import subprocess
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as k  # noqa: E402
from test_up import call, machine, rows, stand_ins, user  # noqa: E402
from testkit import T0, World  # noqa: E402

STUB_CODEX = r'''#!/usr/bin/env python3
import json, os, sys, time
args = sys.argv[1:]
d = os.environ["STUB_DIR"]
with open(os.path.join(d, "codex.log"), "a") as fh:
    fh.write(json.dumps(args) + "\n")
if args == ["--version"]:
    print("codex-cli 0.173.0-stub"); sys.exit(0)
if args[:2] == ["login", "status"]:
    sys.exit(1 if os.path.exists(os.path.join(d, "codex-signed-out")) else 0)
if args == ["update"]:
    print("Codex is up to date"); sys.exit(0)
if args[:1] == ["exec"]:
    is_resume = len(args) > 1 and args[1] == "resume"
    tid = args[2] if is_resume else os.environ.get("STUB_CODEX_TID", "codex-thread-0001")
    print(json.dumps({"type": "thread.started", "thread_id": tid}), flush=True)
    if os.path.exists(os.path.join(d, "codex-stay-alive")):
        time.sleep(30)
    print(json.dumps({"type": "item.completed", "item": {"id": "msg-1", "type": "agent_message", "text": "Codex verdict: MERGE"}}), flush=True)
    print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 100000, "cached_input_tokens": 50000, "output_tokens": 25000}}), flush=True)
    sys.exit(0)
sys.exit(0)
'''

STUB_AGY = r'''#!/usr/bin/env python3
import json, os, sys, time
args = sys.argv[1:]
d = os.environ["STUB_DIR"]
with open(os.path.join(d, "agy.log"), "a") as fh:
    fh.write(json.dumps(args) + "\n")
if args == ["--version"]:
    print("agy 2.0.0-stub"); sys.exit(0)
sid = os.environ.get("STUB_AGY_SID", "agy-conv-0001")
if "--conversation" in args:
    sid = args[args.index("--conversation") + 1]
print(json.dumps({"type": "session", "conversation_id": sid}), flush=True)
if os.path.exists(os.path.join(d, "agy-stay-alive")):
    time.sleep(30)
print(json.dumps({"type": "result", "id": "res-1", "result": "Antigravity triage: all clear", "model": "flash_lite",
                  "usage": {"input_tokens": 200000, "cache_read_tokens": 100000, "output_tokens": 10000}}), flush=True)
sys.exit(0)
'''


def with_all_tools(box):
    k.write_stub(os.path.join(box.bin, "codex"), STUB_CODEX)
    k.write_stub(os.path.join(box.bin, "agy"), STUB_AGY)
    return box


class CodexDriver(unittest.TestCase):
    def setUp(self):
        self.box = with_all_tools(stand_ins(k.Box(k.tmp(self, "zuuba-codex-"), k.ROOT, "maca")))
        self.skills = {"zuuba": os.path.join(k.ROOT, "hats", "zuuba"), "ship": os.path.join(k.ROOT, "playbooks", "ship")}

    def test_skills_and_hooks_install_preserve_user_items_and_support_check(self):
        folder = user(self.box, ".codex", "skills")
        os.makedirs(os.path.join(folder, "ship"))
        with open(os.path.join(folder, "ship", "SKILL.md"), "w") as fh:
            fh.write("mine\n")
        # Check changes nothing
        would = call(self.box, "codex", "install_skills", self.skills, True)
        self.assertEqual([r["state"] for r in would], ["would", "todo"])
        self.assertFalse(os.path.lexists(os.path.join(folder, "zuuba")))
        # Install links zuuba and leaves user's ship alone
        done = call(self.box, "codex", "install_skills", self.skills)
        self.assertEqual([r["state"] for r in done], ["changed", "todo"])
        self.assertEqual(os.path.realpath(os.path.join(folder, "zuuba")), self.skills["zuuba"])
        with open(os.path.join(folder, "ship", "SKILL.md")) as fh:
            self.assertEqual(fh.read(), "mine\n")
        # Hooks preserve user's existing hooks
        hooks_path = user(self.box, ".codex", "hooks.json")
        os.makedirs(os.path.dirname(hooks_path), exist_ok=True)
        with open(hooks_path, "w") as fh:
            json.dump({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "/usr/bin/true"}]}]}}, fh)
        self.assertEqual(call(self.box, "codex", "install_hooks", True)[0]["state"], "would")
        self.assertEqual(call(self.box, "codex", "install_hooks")[0]["state"], "changed")
        self.assertEqual(call(self.box, "codex", "install_hooks")[0]["state"], "ok")
        with open(hooks_path) as fh:
            saved = json.load(fh)
        cmds = [h["command"] for groups in saved["hooks"].values() for g in groups for h in g["hooks"]]
        self.assertIn("/usr/bin/true", cmds)
        self.assertTrue(any("drivers/codex/hooks/change_guard.py" in c for c in cmds))
        self.assertTrue(any("drivers/codex/hooks/session_start.py" in c for c in cmds))

    def test_start_sessions_final_message_resume_stop_and_spend(self):
        started = call(self.box, "codex", "start", "demo-w-1-review", "Review PR #1", self.box.dir, "gpt-6.2-astra", "high")
        self.assertTrue(started["ok"], started)
        # Wait for stub to exit
        time.sleep(0.2)
        sess = call(self.box, "codex", "sessions")
        self.assertEqual(len(sess), 1)
        self.assertEqual((sess[0]["name"], sess[0]["session_id"], sess[0]["state"]),
                         ("demo-w-1-review", "codex-thread-0001", "idle"))
        key, text = call(self.box, "codex", "final_message", "codex-thread-0001")
        self.assertTrue(key)
        self.assertIn("Codex verdict: MERGE", text)
        # Spend reads exec log usage (fresh_in=50k, cache_read=50k*0.1=5k, out=25k*4=100k => 155k)
        since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)).isoformat()
        code = (
            "import datetime as dt, importlib.util, json, sys;"
            "spec = importlib.util.spec_from_file_location('d', sys.argv[1]);"
            "d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d);"
            "print(json.dumps(d.spend(dt.datetime.fromisoformat(sys.argv[2]))))"
        )
        p = subprocess.run([sys.executable, "-c", code, os.path.join(k.ROOT, "drivers", "codex", "driver.py"), since],
                           env=self.box.env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        per_sid, per_model = json.loads(p.stdout)
        self.assertEqual(per_sid["codex-thread-0001"]["iet"], 155000.0)
        self.assertIn("gpt-6.2-astra", per_model)
        # Resume and stop
        res = call(self.box, "codex", "resume", "codex-thread-0001", "demo-w-1-review", "Fix nit", self.box.dir, "gpt-6.2-astra", "xhigh")
        self.assertTrue(res["ok"], res)
        self.assertTrue(call(self.box, "codex", "stop", "demo-w-1-review"))
        sess_after = call(self.box, "codex", "sessions")
        self.assertEqual(sess_after[0]["state"], "ended")

    def test_rollout_transcript_spend_deduplicates_and_subtracts_cached_input(self):
        rollout_dir = user(self.box, ".codex", "sessions", "2026", "12", "07")
        os.makedirs(rollout_dir, exist_ok=True)
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
        lines = [
            {"timestamp": now_iso, "type": "session_meta", "payload": {"id": "rollout-sid-1"}},
            {"timestamp": now_iso, "type": "turn_context", "payload": {"model": "gpt-6.2-sol", "effort": "high"}},
            {"timestamp": now_iso, "type": "event_msg", "payload": {
                "type": "token_count",
                "info": {
                    "last_token_usage": {"input_tokens": 10000, "cached_input_tokens": 6000, "cache_write_input_tokens": 0, "output_tokens": 1000},
                    "total_token_usage": {"total_tokens": 11000},
                },
            }},
        ]
        with open(os.path.join(rollout_dir, "rollout-rollout-sid-1.jsonl"), "w") as fh:
            for row in lines:
                fh.write(json.dumps(row) + "\n")
        since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)).isoformat()
        code = (
            "import datetime as dt, importlib.util, json, sys;"
            "spec = importlib.util.spec_from_file_location('d', sys.argv[1]);"
            "d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d);"
            "print(json.dumps(d.spend(dt.datetime.fromisoformat(sys.argv[2]))))"
        )
        p = subprocess.run([sys.executable, "-c", code, os.path.join(k.ROOT, "drivers", "codex", "driver.py"), since],
                           env=self.box.env, capture_output=True, text=True)
        per_sid, per_model = json.loads(p.stdout)
        # fresh=4000*1 + cached=6000*0.1 + output=1000*4 = 8600
        self.assertEqual(per_sid["rollout-sid-1"]["iet"], 8600.0)
        self.assertEqual(per_model["gpt-6.2-sol"]["input"], 4000)


class AntigravityDriver(unittest.TestCase):
    def setUp(self):
        self.box = with_all_tools(stand_ins(k.Box(k.tmp(self, "zuuba-agy-"), k.ROOT, "maca")))
        self.skills = {"zuuba": os.path.join(k.ROOT, "hats", "zuuba"), "ship": os.path.join(k.ROOT, "playbooks", "ship")}

    def test_install_creates_live_plugin_with_symlinks_and_root_hooks_json(self):
        plugin_dir = user(self.box, ".gemini", "config", "plugins", "zuuba")
        self.assertEqual(call(self.box, "antigravity", "install_skills", self.skills, True)[0]["state"], "would")
        self.assertFalse(os.path.exists(plugin_dir))
        self.assertEqual(call(self.box, "antigravity", "install_skills", self.skills)[0]["state"], "changed")
        self.assertTrue(os.path.isfile(os.path.join(plugin_dir, "plugin.json")))
        self.assertEqual(os.path.realpath(os.path.join(plugin_dir, "skills", "zuuba")), self.skills["zuuba"])
        self.assertEqual(call(self.box, "antigravity", "install_skills", self.skills)[0]["state"], "ok")
        self.assertEqual(call(self.box, "antigravity", "install_hooks", True)[0]["state"], "would")
        self.assertEqual(call(self.box, "antigravity", "install_hooks")[0]["state"], "changed")
        self.assertEqual(call(self.box, "antigravity", "install_hooks")[0]["state"], "ok")
        with open(os.path.join(plugin_dir, "hooks.json")) as fh:
            hooks = json.load(fh)
        self.assertIn("zuuba-change-guard", hooks)
        self.assertIn("zuuba-worktree-cleanup", hooks)
        self.assertIn(k.ROOT, hooks["zuuba-change-guard"]["PreToolUse"][0]["hooks"][0]["command"])

    def test_start_sessions_transcript_asking_and_spend(self):
        started = call(self.box, "antigravity", "start", "demo-w-2-triage", "Triage logs", self.box.dir, "flash_lite", "medium")
        self.assertTrue(started["ok"], started)
        time.sleep(0.2)
        sess = call(self.box, "antigravity", "sessions")
        self.assertEqual(len(sess), 1)
        self.assertEqual((sess[0]["name"], sess[0]["session_id"], sess[0]["state"]),
                         ("demo-w-2-triage", "agy-conv-0001", "idle"))
        key, text = call(self.box, "antigravity", "final_message", "agy-conv-0001")
        self.assertTrue(key)
        self.assertIn("Antigravity triage: all clear", text)
        # Also verify brain transcript.jsonl spend + ask_question detection
        tdir = user(self.box, ".gemini", "antigravity", "brain", "brain-sid-1", ".system_generated", "logs")
        os.makedirs(tdir, exist_ok=True)
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
        with open(os.path.join(tdir, "transcript.jsonl"), "w") as fh:
            fh.write(json.dumps({
                "step_index": 1, "type": "PLANNER_RESPONSE", "created_at": now_iso,
                "model": "gemini-4-neon-high", "input_tokens": 20000, "cache_read_tokens": 10000, "output_tokens": 1000,
                "tool_calls": [{"id": "tc-1", "name": "ask_question", "args": {"questions": [{"question": "Ship?"}]}}],
            }) + "\n")
        ask = call(self.box, "antigravity", "asking", "brain-sid-1")
        self.assertEqual(ask["kind"], "question_dialog")
        since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)).isoformat()
        code = (
            "import datetime as dt, importlib.util, json, sys;"
            "spec = importlib.util.spec_from_file_location('d', sys.argv[1]);"
            "d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d);"
            "print(json.dumps(d.spend(dt.datetime.fromisoformat(sys.argv[2]))))"
        )
        p = subprocess.run([sys.executable, "-c", code, os.path.join(k.ROOT, "drivers", "antigravity", "driver.py"), since],
                           env=self.box.env, capture_output=True, text=True)
        per_sid, per_model = json.loads(p.stdout)
        # fresh=10000*1 + cache_read=10000*0.1 + output=1000*6 = 17000
        self.assertEqual(per_sid["brain-sid-1"]["iet"], 17000.0)
        self.assertIn("gemini-4-neon-high", per_model)

    def test_conversation_service_fallback_when_cli_absent(self):
        os.unlink(os.path.join(self.box.bin, "agy"))
        seen = []

        class LS(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                seen.append((self.path, body))
                self.send_response(200)
                self.end_headers()
                if self.path.endswith("/CreateConversation"):
                    resp = {"conversation": {"id": "ls-conv-42", "state": {"runState": "RUN_STATE_RUNNING"}}}
                else:
                    resp = {"conversation": {"id": "ls-conv-42", "state": {"runState": "RUN_STATE_IDLE"}}}
                self.wfile.write(json.dumps(resp).encode("utf-8"))

            def log_message(self, *_args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), LS)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        ls_env = {"ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:%d" % server.server_address[1], "ANTIGRAVITY_CSRF_TOKEN": "tok-1"}
        self.assertEqual(call(self.box, "antigravity", "ready", **ls_env)[0]["state"], "ok")
        started = call(self.box, "antigravity", "start", "demo-w-9-ls", "Do thing", self.box.dir, "pro", "high", **ls_env)
        self.assertTrue(started["ok"], started)
        sess = call(self.box, "antigravity", "sessions", **ls_env)
        self.assertEqual((sess[0]["session_id"], sess[0]["state"]), ("ls-conv-42", "idle"))
        self.assertTrue(any(p.endswith("/CreateConversation") for p, _ in seen))
        started = call(self.box, "antigravity", "start", "demo-w-10-build", "Build", self.box.dir, "neon", "high", **ls_env)
        self.assertTrue(started["ok"], started)
        self.assertEqual(seen[-1][1]["model"], "gemini-4-neon-high")
        self.assertEqual(call(self.box, "antigravity", "watch_hint", "demo-w-10-build"), "agy --conversation ls-conv-42")
        self.assertEqual(call(self.box, "antigravity", "worker_model", "flash", "medium", False, **ls_env), "flash")


class MultiToolIntegration(unittest.TestCase):
    def test_up_installs_skills_and_hooks_for_all_installed_tools(self):
        w = World(self)
        a = with_all_tools(machine(w))
        r = a.at(T0, "up", "--name", "maca")
        self.assertEqual(r.status, 0, r)
        # Claude Code, Codex, and Antigravity all received live skills and hooks
        self.assertTrue(os.path.islink(user(a, ".claude", "skills", "zuuba")))
        self.assertTrue(os.path.islink(user(a, ".codex", "skills", "zuuba")))
        self.assertTrue(os.path.islink(user(a, ".gemini", "config", "plugins", "zuuba", "skills", "zuuba")))
        self.assertTrue(os.path.isfile(user(a, ".codex", "hooks.json")))
        self.assertTrue(os.path.isfile(user(a, ".gemini", "config", "plugins", "zuuba", "hooks.json")))
        step_rows = rows(r)
        self.assertIn("the manager's skill and the playbooks (codex)", step_rows)
        self.assertIn("the manager's skill and the playbooks (antigravity)", step_rows)

    def test_mixed_tool_per_job_dispatch_capacity_pending_and_spend(self):
        w = World(self, **{
            "ai_tool.jobs.review": {"driver": "codex", "model": "gpt-6.2-astra", "effort": "high"},
            "ai_tool.jobs.log_reading": {"driver": "antigravity", "model": "flash_lite", "effort": "medium"},
        })
        a = with_all_tools(stand_ins(w.machine("maca")))
        ctx = a.run("context")
        self.assertEqual(ctx.json["jobs"]["review"]["driver"], "codex")
        self.assertEqual(ctx.json["jobs"]["log_reading"]["driver"], "antigravity")
        self.assertNotIn("driver", ctx.json["jobs"]["build"])

        # Spawn review on Codex and log_reading on Antigravity
        r1 = a.run("spawn", "demo-w-1-rev", "--brief", a.brief(), "--job", "review")
        self.assertEqual((r1.status, r1.json["ok"], r1.json["driver"]), (0, True, "codex"), r1)
        r2 = a.run("spawn", "demo-w-2-tri", "--brief", a.brief(), "--job", "log_reading")
        self.assertEqual((r2.status, r2.json["ok"], r2.json["driver"]), (0, True, "antigravity"), r2)

        time.sleep(0.25)
        # Capacity sees live workers across both drivers
        load = a.run("load")
        self.assertEqual(sorted(x["name"] for x in load.json["workers"]), ["demo-w-1-rev", "demo-w-2-tri"])
        # Pending reads each driver's final message
        pend = a.run("pending")
        by_name = {x["name"]: x["ask"]["text"] for x in pend.json["waiting"]}
        self.assertIn("Codex verdict: MERGE", by_name.get("demo-w-1-rev", ""))
        self.assertIn("Antigravity triage: all clear", by_name.get("demo-w-2-tri", ""))
        # Budget aggregates spend across both drivers (155k + 170k = 325k -> 0.33M)
        bud = a.run("budget")
        self.assertGreater(bud.json["day_used_m"], 0.3)
        self.assertEqual(sorted(x["name"] for x in bud.json["sessions"]), ["demo-w-1-rev", "demo-w-2-tri"])
        # Stop routes to each worker's own driver
        self.assertTrue(a.run("stop", "demo-w-1-rev").json["stopped"])
        self.assertTrue(a.run("stop", "demo-w-2-tri").json["stopped"])
        self.assertEqual(a.run("load").json["workers"], [])

    def test_tools_command_lists_all_shipped_drivers_sources_local_models_and_profile(self):
        w = World(self, **{
            "ai_tool.jobs.review": {"driver": "codex", "model": "gpt-6.2-astra", "effort": "high"},
        })
        a = with_all_tools(stand_ins(w.machine("maca")))
        # Seed a local Codex models_cache.json inside the sealed temporary HOME
        cache_path = user(a, ".codex", "models_cache.json")
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        with open(cache_path, "w") as fh:
            json.dump({"models": [
                {"slug": "gpt-6.2-sol", "visibility": "list", "default_reasoning_level": "low",
                 "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}]},
                {"slug": "gpt-hidden", "visibility": "hide"},
            ]}, fh)
        r = a.run("tools")
        self.assertEqual((r.status, r.json["ok"]), (0, True), r)
        tools_map = r.json["tools"]
        self.assertEqual(sorted(tools_map), ["antigravity", "claude-code", "codex"])
        for name, info in tools_map.items():
            self.assertTrue(os.path.isfile(info["driver_file"]), name)
            self.assertTrue(os.path.isfile(info["guide_file"]), name)
            self.assertTrue(info["sources"], name)
            self.assertRegex(info["guide_checked"] or "", r"^20\d{2}-\d{2}-\d{2}$", name)
        self.assertEqual(tools_map["codex"]["local_models"],
                         [{"slug": "gpt-6.2-sol", "default_effort": "low", "efforts": ["low", "high"]}])
        self.assertEqual(r.json["project_profile"]["driver"], "claude-code")
        self.assertEqual(r.json["project_profile"]["jobs"]["review"]["driver"], "codex")
        # Single-tool filter and unknown-tool refusal
        one = a.run("tools", "--tool", "antigravity")
        self.assertEqual((one.status, list(one.json["tools"])), (0, ["antigravity"]), one)
        self.assertEqual(a.run("tools", "--tool", "abacus").status, 2)

    def test_antigravity_change_guard_passes_through_with_empty_stdout(self):
        hook = os.path.join(k.ROOT, "drivers", "antigravity", "hooks", "change_guard.py")
        payload = json.dumps({"toolCall": {"name": "run_command", "args": {"CommandLine": "ls -la"}}, "cwd": k.ROOT})
        p = subprocess.run([sys.executable, hook], input=payload, capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout), (0, ""))


class ProviderSwitchingAndFailover(unittest.TestCase):
    def test_pinned_build_resume_and_independent_review(self):
        w = World(self)
        a = with_all_tools(stand_ins(w.machine("maca")))
        brief = a.brief()
        build = a.run("spawn", "demo-w-1-build", "--brief", brief, "--driver", "antigravity",
                      "--model", "neon", "--effort", "high")
        self.assertEqual(build.status, 0, build)
        self.assertTrue(build.json["spawned"], build)
        self.assertEqual(build.json["effort"], "high")
        self.assertTrue(a.run("stop", "demo-w-1-build").json["stopped"])
        resumed = a.run("resume", "demo-w-1-build", "--message", "Fix the review findings")
        self.assertTrue(resumed.json["resumed"], resumed)
        with open(os.path.join(a.env["STUB_DIR"], "agy.log")) as fh:
            runs = [args for args in map(json.loads, fh) if "-p" in args]
        self.assertEqual(len(runs), 2)
        for args in runs:
            self.assertEqual(args[args.index("--model") + 1], "gemini-4-neon-high")
        self.assertEqual(runs[1][runs[1].index("--conversation") + 1], "agy-conv-0001")
        review = a.run("spawn", "demo-w-2-review", "--brief", brief, "--job", "review", "--driver", "codex")
        self.assertEqual((review.json["driver"], review.json["model"]), ("codex", "gpt-6.2-astra"), review)
        next_job = a.run("spawn", "demo-w-3-next", "--brief", brief)
        self.assertEqual(next_job.json["driver"], "claude-code", next_job)

    def test_refuses_unknown_effort_and_model_before_starting(self):
        w = World(self)
        a = with_all_tools(stand_ins(w.machine("maca")))
        for flags in (["--model", "unlisted"], ["--model", "neon", "--effort", "max"]):
            run = a.run("spawn", "demo-w-1-build", "--brief", a.brief(), "--driver", "antigravity", *flags)
            self.assertEqual(run.status, 2, run)
        path = os.path.join(a.env["STUB_DIR"], "agy.log")
        if os.path.exists(path):
            with open(path) as fh:
                self.assertFalse(any("-p" in json.loads(line) for line in fh))

    def test_manual_override_syncs_across_machines_and_one_off_driver_flag_works(self):
        w = World(self, **{"ai_tool.fallback": ["codex", "antigravity"]})
        a = with_all_tools(stand_ins(w.machine("maca")))
        b = with_all_tools(stand_ins(w.machine("macb")))

        # Live override on maca reaches macb through shared refs
        r = a.run("provider", "use", "codex")
        self.assertEqual((r.status, r.json["override"]), (0, "codex"), r)
        self.assertEqual(b.run("provider", "status").json["override"], "codex")
        self.assertEqual(b.run("provider", "status").json["effective_by_job"]["build"], "codex")

        # Spawning uses Codex and Codex's own DEFAULT_JOBS model (not Claude's "opus")
        sp = a.run("spawn", "demo-w-1-ovr", "--brief", a.brief())
        self.assertEqual((sp.status, sp.json["ok"], sp.json["driver"], sp.json["model"]),
                         (0, True, "codex", "gpt-6.2-sol"), sp)

        # One-off --driver overrides without changing the shared override
        sp2 = a.run("spawn", "demo-w-2-one", "--brief", a.brief(), "--driver", "antigravity")
        self.assertEqual((sp2.status, sp2.json["ok"], sp2.json["driver"], sp2.json["model"]),
                         (0, True, "antigravity", "pro"), sp2)

        # Reset back to automatic profile routing
        auto = a.run("provider", "auto")
        self.assertIsNone(auto.json["override"])
        self.assertEqual(b.run("provider", "status").json["effective_by_job"]["build"], "claude-code")

    def test_automatic_failover_on_rate_limit_error_and_cooldown_clear(self):
        w = World(self, **{"ai_tool.fallback": ["codex", "antigravity"], "ai_tool.cooldown_minutes": 45})
        a = with_all_tools(stand_ins(w.machine("maca")))
        # Make primary claude stub return a 429 rate-limit error on --bg
        k.write_stub(os.path.join(a.bin, "claude"),
                     "#!/usr/bin/env python3\nimport sys\n"
                     "if '--bg' in sys.argv:\n"
                     "    print('Error 429: You have hit your 5-hour limit', file=sys.stderr); sys.exit(1)\n"
                     "print('[]')\n")
        sp = a.run("spawn", "demo-w-3-rl", "--brief", a.brief())
        self.assertEqual((sp.status, sp.json["ok"], sp.json["driver"], sp.json["switched_from"]),
                         (0, True, "codex", "claude-code"), sp)
        st = a.run("provider", "status").json
        self.assertIn("claude-code", st["cooldowns"])
        self.assertEqual(st["effective_by_job"]["build"], "codex")
        # Clearing cooldown restores primary
        clr = a.run("provider", "clear", "claude-code").json
        self.assertNotIn("claude-code", clr["cooldowns"])
        self.assertEqual(clr["effective_by_job"]["build"], "claude-code")

    def test_automatic_failover_on_per_driver_daily_cap(self):
        w = World(self, **{
            "ai_tool.fallback": ["codex"],
            "budget.ai.day": 200,
            "budget.ai.by_driver": {"claude-code": 1},
        })
        a = with_all_tools(stand_ins(w.machine("maca")))
        # Record a prior claude-code session with >1M IET today
        os.makedirs(a.home, exist_ok=True)
        with open(os.path.join(a.home, "workers.json"), "w") as fh:
            json.dump({"demo-w-0-old": {"driver": "claude-code", "session_id": "sess-big", "sessions": ["sess-big"]}}, fh)
        tdir = os.path.join(a.env.get("ZUUBA_TRANSCRIPTS") or user(a, ".claude", "projects"), "demo")
        os.makedirs(tdir, exist_ok=True)
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
        with open(os.path.join(tdir, "sess-big.jsonl"), "w") as fh:
            fh.write(json.dumps({
                "timestamp": now_iso, "sessionId": "sess-big", "requestId": "req-1",
                "message": {"id": "m-1", "model": "opus", "usage": {"input_tokens": 1_500_000, "output_tokens": 100_000}},
            }) + "\n")
        sp = a.run("spawn", "demo-w-4-cap", "--brief", a.brief())
        self.assertEqual((sp.status, sp.json["ok"], sp.json["driver"], sp.json["switched_from"]),
                         (0, True, "codex", "claude-code"), sp)
        self.assertTrue(any("daily driver cap reached" in s["why"] for s in sp.json["skipped_drivers"]))

    def test_pending_detects_quota_exhaustion_and_records_cooldown(self):
        w = World(self, **{"ai_tool.fallback": ["antigravity"]})
        a = with_all_tools(stand_ins(w.machine("maca")))
        # Stub codex to exit with a quota-exceeded message
        k.write_stub(os.path.join(a.bin, "codex"),
                     "#!/usr/bin/env python3\nimport json, sys\n"
                     "print(json.dumps({'type': 'thread.started', 'thread_id': 'codex-q-1'}), flush=True)\n"
                     "print(json.dumps({'type': 'item.completed', 'item': {'id': 'm1', 'type': 'agent_message', "
                     "'text': 'Error: usage limit reached, try again at 18:00'}}), flush=True)\n")
        sp = a.run("spawn", "demo-w-5-q", "--brief", a.brief(), "--driver", "codex")
        self.assertTrue(sp.json["ok"], sp)
        time.sleep(0.2)
        pend = a.run("pending").json
        row = next(x for x in pend["waiting"] if x["name"] == "demo-w-5-q")
        self.assertTrue(row["ask"].get("quota_exhausted"))
        self.assertIn("codex", a.run("provider", "status").json["cooldowns"])


if __name__ == "__main__":
    unittest.main()
