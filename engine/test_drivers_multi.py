"""Codex and Antigravity drivers, multi-tool `zuuba up`, and per-job mixed dispatch.

Every test runs in a temporary HOME with sealed PATH and stand-ins, never
reaching the real home folder or real AI tool binaries.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import datetime as dt
import http.server
import importlib.util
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
    if "--approve-for-me" in args and ("-s" in args or "--sandbox" in args):
        print("error: --sandbox cannot be used with --approve-for-me", file=sys.stderr)
        sys.exit(2)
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
def refuse(error):
    # What agy 1.5.28 does with a model it will not run: about two seconds, then this.
    time.sleep(float(os.environ.get("STUB_AGY_REFUSE_DELAY", "0")))
    print("error: " + error, flush=True)
    print(json.dumps({"event": "result", "result": {"conversation_id": "", "status": "ERROR", "error": error,
                                                     "finished_reason": "error"}}), flush=True)
    sys.exit(1)
model = args[args.index("--model") + 1] if "--model" in args else ""
if os.environ.get("STUB_AGY_REFUSE"):
    refuse(os.environ["STUB_AGY_REFUSE"])
if model in ("pro", "flash", "flash_lite"):
    refuse("invalid model selection (--model %s): model %s is not recognized" % (model, model))
if "--effort" in args and (model.endswith(("-low", "-medium", "-high", "-xhigh")) or "orchestrator" in model):
    refuse("invalid model selection: --effort is not supported for model %s" % model)
sid = os.environ.get("STUB_AGY_SID", "agy-conv-0001")
if "--resume" in args:
    sid = args[args.index("--resume") + 1]
print(json.dumps({"type": "session", "conversation_id": sid}), flush=True)
if os.path.exists(os.path.join(d, "agy-fail-after-start")):
    time.sleep(1.5)
    refuse("RESOURCE_EXHAUSTED: the model is out of quota")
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
        with open(os.path.join(self.box.env["STUB_DIR"], "codex.log")) as fh:
            launch = next(args for args in map(json.loads, fh) if args[:1] == ["exec"])
        self.assertIn("--dangerously-bypass-approvals-and-sandbox", launch)
        self.assertNotIn("--approve-for-me", launch)
        self.assertNotIn("-s", launch)
        self.assertNotIn("--sandbox", launch)
        # Wait for stub to exit
        time.sleep(0.2)
        sess = call(self.box, "codex", "sessions")
        self.assertEqual(len(sess), 1)
        self.assertEqual((sess[0]["name"], sess[0]["session_id"], sess[0]["state"]),
                         ("demo-w-1-review", "codex-thread-0001", "idle"))
        key, text = call(self.box, "codex", "final_message", "codex-thread-0001")
        self.assertTrue(key)
        self.assertIn("Codex verdict: MERGE", text)
        # Spend reads exec log usage (fresh_in=50k, cache_read=50k*0.05=2.5k, out=25k*5=125k => 177.5k)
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
        self.assertEqual(per_sid["codex-thread-0001"]["iet"], 177500.0)
        self.assertIn("gpt-6.2-astra", per_model)
        # Resume and stop
        res = call(self.box, "codex", "resume", "codex-thread-0001", "demo-w-1-review", "Fix nit", self.box.dir, "gpt-6.2-astra", "xhigh")
        self.assertTrue(res["ok"], res)
        with open(os.path.join(self.box.env["STUB_DIR"], "codex.log")) as fh:
            resumed_cmd = next(args for args in map(json.loads, fh) if args[:2] == ["exec", "resume"])
        self.assertIn("--dangerously-bypass-approvals-and-sandbox", resumed_cmd)
        self.assertNotIn("--approve-for-me", resumed_cmd)
        self.assertTrue(call(self.box, "codex", "stop", "demo-w-1-review"))
        sess_after = call(self.box, "codex", "sessions")
        self.assertEqual(sess_after[0]["state"], "ended")

    def test_sandbox_args_include_worktree_common_dir_and_valid_unicode_toml(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("codex_sb", os.path.join(k.ROOT, "drivers", "codex", "driver.py"))
        drv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(drv)
        uni_dir = os.path.join(self.box.dir, "proj-\U0001f680-caf\u00e9")
        os.makedirs(uni_dir, exist_ok=True)
        args = drv._sandbox_args(uni_dir)
        fs_arg = next(a for a in args if a.startswith("permissions.zuuba.filesystem="))
        self.assertIn("proj-\U0001f680-caf\u00e9", fs_arg)
        self.assertNotIn("\\ud83d", fs_arg.lower())
        repo = os.path.join(self.box.dir, "sb-repo")
        os.makedirs(repo, exist_ok=True)
        subprocess.run(["git", "-C", repo, "init", "-q"], check=True)
        subprocess.run(["git", "-C", repo, "config", "user.email", "t@example.com"], check=True)
        subprocess.run(["git", "-C", repo, "config", "user.name", "Test"], check=True)
        subprocess.run(["git", "-C", repo, "commit", "-q", "--allow-empty", "-m", "init"], check=True)
        wt = os.path.join(self.box.dir, "wt-1")
        subprocess.run(["git", "-C", repo, "worktree", "add", "-q", "-b", "wt-test", wt], check=True)
        wt_args = drv._sandbox_args(wt)
        wt_fs = next(a for a in wt_args if a.startswith("permissions.zuuba.filesystem="))
        self.assertIn(os.path.realpath(os.path.join(repo, ".git")), wt_fs)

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
        # The same usage on a GPT-6 model, whose cache read costs 0.1x, not 0.05x.
        luna = [dict(lines[0], payload={"id": "rollout-sid-2"}),
                dict(lines[1], payload={"model": "gpt-6-luna", "effort": "medium"}), lines[2]]
        with open(os.path.join(rollout_dir, "rollout-rollout-sid-2.jsonl"), "w") as fh:
            for row in luna:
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
        # fresh=4000*1 + cached=6000*0.05 + output=1000*5 = 9300
        self.assertEqual(per_sid["rollout-sid-1"]["iet"], 9300.0)
        self.assertEqual(per_model["gpt-6.2-sol"]["input"], 4000)
        # fresh=4000*1 + cached=6000*0.1 + output=1000*5 = 9600
        self.assertEqual(per_sid["rollout-sid-2"]["iet"], 9600.0)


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
        with open(os.path.join(self.box.env["STUB_DIR"], "agy.log")) as fh:
            launch = json.loads(fh.readline())
        self.assertIn("--dangerously-skip-permissions", launch)
        self.assertIn("--effort", launch)
        self.assertIn("medium", launch)
        time.sleep(0.2)
        with open(os.path.join(self.box.dir, "agy.log")) as fh:
            first_call = json.loads(fh.readline())
        self.assertEqual(first_call[first_call.index("--effort") + 1], "medium")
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
        # The same usage on a Gemini 3.x model, whose cache read costs 0.1x, not 0.05x.
        flash_dir = user(self.box, ".gemini", "antigravity", "brain", "brain-sid-2", ".system_generated", "logs")
        os.makedirs(flash_dir, exist_ok=True)
        with open(os.path.join(flash_dir, "transcript.jsonl"), "w") as fh:
            fh.write(json.dumps({
                "step_index": 1, "type": "PLANNER_RESPONSE", "created_at": now_iso,
                "model": "gemini-3.8-flash-medium", "input_tokens": 20000, "cache_read_tokens": 10000, "output_tokens": 1000,
            }) + "\n")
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
        # fresh=10000*1 + cache_read=10000*0.05 + output=1000*5 = 15500
        self.assertEqual(per_sid["brain-sid-1"]["iet"], 15500.0)
        self.assertIn("gemini-4-neon-high", per_model)
        # fresh=10000*1 + cache_read=10000*0.1 + output=1000*5 = 16000
        self.assertEqual(per_sid["brain-sid-2"]["iet"], 16000.0)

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
        self.assertEqual(next(b for p, b in seen if p.endswith("/CreateConversation"))["model"], "gemini-4-neon")


class AntigravityModelsAndFailedRuns(unittest.TestCase):
    """agy takes model families with --effort, refuses Zuuba's old tier names, and
    a run it refuses is a failure the manager hears about, never an idle worker."""

    def setUp(self):
        self.box = with_all_tools(stand_ins(k.Box(k.tmp(self, "zuuba-agy-models-"), k.ROOT, "maca")))

    def test_model_and_effort_become_arguments_agy_takes(self):
        cases = [
            (("pro", "medium"), ["--model", "gemini-4-neon", "--effort", "medium"]),
            (("flash_lite", "medium"), ["--model", "gemini-4-hydrogen", "--effort", "medium"]),
            (("gemini-4-neon", "xhigh"), ["--model", "gemini-4-neon", "--effort", "xhigh"]),
            (("gemini-4-carbon", "xhigh"), ["--model", "gemini-4-carbon", "--effort", "high"]),
            (("gemini-4-neon-high", "medium"), ["--model", "gemini-4-neon-high"]),
            (("Orchestrator (Neon)", "high"), ["--model", "Orchestrator (Neon)"]),
            (("gemini-4-hydrogen", None), ["--model", "gemini-4-hydrogen"]),
            ((None, "low"), ["--effort", "low"]),
        ]
        for (model, effort), want in cases:
            self.assertEqual(call(self.box, "antigravity", "model_args", model, effort), want, (model, effort))
        spec = importlib.util.spec_from_file_location("agy_driver", os.path.join(k.ROOT, "drivers", "antigravity", "driver.py"))
        drv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(drv)
        for job in drv.DEFAULT_JOBS.values():
            self.assertIn(job["model"], drv.MODELS)
            self.assertIn(job.get("effort", "low"), drv.MODEL_EFFORTS[job["model"]])

    def test_a_model_agy_refuses_fails_the_start_with_its_words(self):
        started = call(self.box, "antigravity", "start", "demo-w-3-bad", "Build", self.box.dir,
                       "gemini-4-neon", "medium", STUB_AGY_REFUSE_DELAY="2",
                       STUB_AGY_REFUSE="invalid model selection: --effort is not supported for model gemini-4-neon")
        self.assertFalse(started["ok"], started)
        self.assertIn("--effort is not supported", started["error"])
        self.assertEqual(call(self.box, "antigravity", "sessions"), [])
        # The old tier name is no longer passed through to be refused.
        started = call(self.box, "antigravity", "start", "demo-w-3-ok", "Build", self.box.dir, "pro", "medium",
                       STUB_AGY_REFUSE_DELAY="2")
        self.assertTrue(started["ok"], started)

    def test_a_run_refused_after_start_is_reported_failed_once(self):
        w = World(self, **{"ai_tool.jobs.build": {"driver": "antigravity", "model": "pro", "effort": "medium"}})
        a = with_all_tools(stand_ins(w.machine("maca")))
        open(os.path.join(a.env["STUB_DIR"], "agy-fail-after-start"), "w").close()
        sp = a.run("spawn", "demo-w-6-quota", "--brief", a.brief(), "--job", "build")
        self.assertEqual((sp.status, sp.json["ok"], sp.json["driver"]), (0, True, "antigravity"), sp)
        time.sleep(2.5)
        row = next(s for s in call(a, "antigravity", "sessions") if s["name"] == "demo-w-6-quota")
        self.assertEqual((row["state"], row["pid"]), ("ended", None), row)
        self.assertIn("out of quota", row["error"])
        pend = a.run("pending").json["waiting"]
        failed = [x for x in pend if x["name"] == "demo-w-6-quota"]
        self.assertEqual([x["ask"]["kind"] for x in failed], ["failed"], pend)
        self.assertIn("out of quota", failed[0]["ask"]["text"])
        self.assertTrue(failed[0]["ask"].get("quota_exhausted"))
        self.assertIn("antigravity", a.run("provider", "status").json["cooldowns"])
        self.assertEqual([x for x in a.run("pending").json["waiting"] if x["name"] == "demo-w-6-quota"], [])
        # Resumed with the same session id, it fails the same way again: a new run, reported again.
        self.assertTrue(a.run("resume", "demo-w-6-quota", "--message", "carry on").json["resumed"])
        time.sleep(2.5)
        again = [x for x in a.run("pending").json["waiting"] if x["name"] == "demo-w-6-quota"]
        self.assertEqual([x["ask"]["kind"] for x in again], ["failed"], again)

    def test_the_managers_own_failed_run_is_not_a_failed_worker(self):
        # The watcher restarts the manager and reads its usage limit itself; pending is for workers and sessions.
        w = World(self, **{"ai_tool.jobs.manager": {"driver": "antigravity", "model": "pro", "effort": "medium"}})
        a = with_all_tools(stand_ins(w.machine("maca")))
        manager = "zuuba-" + a.run("context").json["slug"]
        open(os.path.join(a.env["STUB_DIR"], "agy-fail-after-start"), "w").close()
        self.assertTrue(call(a, "antigravity", "start", manager, "/zuuba run", a.repo, "pro", "medium")["ok"])
        time.sleep(2.5)
        row = next(s for s in call(a, "antigravity", "sessions") if s["name"] == manager)
        self.assertEqual(row["state"], "ended", row)
        self.assertIn("out of quota", row["error"])
        self.assertEqual([x for x in a.run("pending").json["waiting"] if x["name"] == manager], [])
        self.assertNotIn("antigravity", a.run("provider", "status").json["cooldowns"])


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
        self.assertEqual(tools_map["antigravity"]["model_efforts"], {
            "gemini-4-neon": ["low", "medium", "high", "xhigh"],
            "gemini-4-hydrogen": ["low", "medium", "high", "xhigh"],
            "gemini-4-carbon": ["low", "medium", "high"],
        })
        self.assertIsNone(tools_map["claude-code"]["model_efforts"])
        self.assertIsNone(tools_map["codex"]["model_efforts"])
        self.assertEqual(r.json["project_profile"]["driver"], "claude-code")
        self.assertEqual(r.json["project_profile"]["jobs"]["review"]["driver"], "codex")
        self.assertIsNone(r.json["project_profile"]["stages"])
        # Single-tool filter and unknown-tool refusal
        one = a.run("tools", "--tool", "antigravity")
        self.assertEqual((one.status, list(one.json["tools"])), (0, ["antigravity"]), one)
        self.assertEqual(a.run("tools", "--tool", "abacus").status, 2)

    def test_antigravity_change_guard_passes_through_with_an_explicit_allow(self):
        # `decision` is required in Antigravity's PreToolUse output; `allow` hands
        # the call on to the user's own permission rules, unlike `auto_approve`.
        hook = os.path.join(k.ROOT, "drivers", "antigravity", "hooks", "change_guard.py")
        for payload in (json.dumps({"toolCall": {"name": "run_command", "args": {"CommandLine": "ls -la"}}, "cwd": k.ROOT}),
                        "not json"):
            p = subprocess.run([sys.executable, hook], input=payload, capture_output=True, text=True)
            self.assertEqual((p.returncode, json.loads(p.stdout)), (0, {"decision": "allow"}), payload)

    def test_a_cache_read_weighs_what_its_model_charges(self):
        # Pricing pages, 2026-12-07. OpenAI: 0.05x input on GPT-6.2 and 6.1,
        # 0.1x on every GPT-6 model. Gemini: 0.05x on Gemini 4, 0.1x on 3.x.
        import importlib.util
        expect = {"codex": {"gpt-6.2-sol": 50.0, "gpt-6.2-astra": 50.0, "gpt-6.1-sol": 50.0, "gpt-6.1-terra": 50.0,
                            "gpt-6-luna": 100.0, "gpt-6-astra": 100.0, "gpt-6-sol": 100.0},
                  "antigravity": {"gemini-4-neon-high": 50.0, "gemini-3.8-flash-medium": 100.0}}
        for tool, by_model in expect.items():
            spec = importlib.util.spec_from_file_location("d_" + tool, os.path.join(k.ROOT, "drivers", tool, "driver.py"))
            drv = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(drv)
            got = {model: drv._iet(0, 0, 1000, 0, model) for model in by_model}
            self.assertEqual(got, by_model, tool)


class ProviderSwitchingAndFailover(unittest.TestCase):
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
                         (0, True, "antigravity", "gemini-4-neon"), sp2)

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

    def test_a_report_that_mentions_a_limit_is_work_not_an_outage(self):
        w = World(self, **{"ai_tool.fallback": ["antigravity"]})
        a = with_all_tools(stand_ins(w.machine("maca")))
        report = ("DONE: the AI endpoint now answers 429 AI_COST_CAP_REACHED once a store passes its cap, "
                  "the login rate limit test is fixed, and the usage limit banner ships. " + "Details. " * 40)
        k.write_stub(os.path.join(a.bin, "codex"),
                     "#!/usr/bin/env python3\nimport json, sys\n"
                     "print(json.dumps({'type': 'thread.started', 'thread_id': 'codex-r-1'}), flush=True)\n"
                     "print(json.dumps({'type': 'item.completed', 'item': {'id': 'm1', 'type': 'agent_message', "
                     "'text': %r}}), flush=True)\n" % report)
        sp = a.run("spawn", "demo-w-8-cap", "--brief", a.brief(), "--driver", "codex")
        self.assertTrue(sp.json["ok"], sp)
        time.sleep(0.2)
        row = next(x for x in a.run("pending").json["waiting"] if x["name"] == "demo-w-8-cap")
        self.assertFalse(row["ask"].get("quota_exhausted"))
        self.assertNotIn("codex", a.run("provider", "status").json["cooldowns"])

    def test_quota_is_read_from_the_providers_record_before_any_words(self):
        import providers

        class Words:
            def is_quota_error(self, text):
                return "limit" in text

        class Record(Words):
            def __init__(self, hit):
                self.hit = hit

            def session_quota(self, sid):
                return self.hit

        self.assertTrue(providers.quota_in_final(Words(), "s", "You've hit your usage limit."))
        self.assertFalse(providers.quota_in_final(Words(), "s", "Fixed the rate limit. " * 30))
        self.assertFalse(providers.quota_in_final(Record(False), "s", "You've hit your usage limit."))
        # A record it cannot find leaves the short limit notice to decide.
        self.assertTrue(providers.quota_in_final(Record(None), "s", "You've hit your usage limit."))
        self.assertTrue(providers.quota_in_final(Record(True), "s", "a long report " * 50))

    def test_automatic_failover_skips_unstarted_missing_binary_driver(self):
        w = World(self, **{"ai_tool.fallback": ["codex", "antigravity"]})
        a = with_all_tools(stand_ins(w.machine("maca")))
        a.run("provider", "cooldown", "claude-code", "--minutes", "30", "--reason", "limit")
        os.unlink(os.path.join(a.bin, "codex"))
        sp = a.run("spawn", "demo-w-6-miss", "--brief", a.brief())
        self.assertEqual((sp.status, sp.json["ok"], sp.json["driver"], sp.json["switched_from"]),
                         (0, True, "antigravity", "claude-code"), sp)
        self.assertTrue(any(s["driver"] == "codex" for s in sp.json["skipped_drivers"]))


class ProjectSyncAndWorkerCli(unittest.TestCase):
    def setUp(self):
        self.box = with_all_tools(stand_ins(k.Box(k.tmp(self, "zuuba-sync-"), k.ROOT, "maca")))

    def test_antigravity_binary_detects_local_bin_and_ensure_worker_ready_installs_cli(self):
        os.unlink(os.path.join(self.box.bin, "agy"))
        would = call(self.box, "antigravity", "ensure_worker_ready", True)
        self.assertEqual(would[0]["state"], "would")
        self.assertFalse(os.path.exists(user(self.box, ".local", "bin", "agy")))

        installer = os.path.join(self.box.dir, "install-agy.sh")
        with open(installer, "w") as fh:
            fh.write(
                "#!/bin/sh\n"
                "mkdir -p \"$HOME/.local/bin\"\n"
                "cat > \"$HOME/.local/bin/agy\" <<'EOF'\n"
                "#!/bin/sh\n"
                "echo 'agy 2.1.0-local'\n"
                "EOF\n"
                "chmod +x \"$HOME/.local/bin/agy\"\n"
            )
        os.chmod(installer, 0o755)
        done = call(self.box, "antigravity", "ensure_worker_ready", False, ZUUBA_AGY_INSTALLER=installer)
        self.assertEqual(done[0]["state"], "changed", done)
        self.assertIn("2.1.0-local", done[0]["found"])
        self.assertEqual(call(self.box, "antigravity", "binary"), user(self.box, ".local", "bin", "agy"))
        again = call(self.box, "antigravity", "ensure_worker_ready", False, ZUUBA_AGY_INSTALLER=installer)
        self.assertEqual(again[0]["state"], "ok", again)

    def test_project_hook_adapter_scopes_to_checkout_and_worktree_and_translates_deny(self):
        base = k.tmp(self, "zuuba-phook-")
        repo = os.path.join(base, "repo")
        wt = os.path.join(base, "wt")
        other = os.path.join(base, "other")
        os.makedirs(repo)
        os.makedirs(other)
        for cmd in (
            ["git", "-C", repo, "init", "-q"],
            ["git", "-C", repo, "config", "user.email", "t@example.com"],
            ["git", "-C", repo, "config", "user.name", "Test"],
        ):
            subprocess.run(cmd, check=True)
        hook_script = os.path.join(repo, ".claude", "hooks", "gate.sh")
        os.makedirs(os.path.dirname(hook_script), exist_ok=True)
        with open(hook_script, "w") as fh:
            fh.write(
                "#!/usr/bin/env python3\n"
                "import json, os, sys\n"
                "data = json.load(sys.stdin)\n"
                "cmd = (data.get('tool_input') or {}).get('command', '')\n"
                "if 'pnpm test' in cmd:\n"
                "    sys.stderr.write('BLOCKED in ' + os.environ.get('CLAUDE_PROJECT_DIR', ''))\n"
                "    sys.exit(2)\n"
            )
        os.chmod(hook_script, 0o755)
        subprocess.run(["git", "-C", repo, "add", "."], check=True)
        subprocess.run(["git", "-C", repo, "commit", "-q", "-m", "init"], check=True)
        subprocess.run(["git", "-C", repo, "worktree", "add", "-q", "-b", "feat/x", wt], check=True)

        cfg_path = os.path.join(base, "project_hooks.json")
        with open(cfg_path, "w") as fh:
            json.dump({
                "checkout": repo,
                "hooks": {
                    "PreToolUse": ['"$CLAUDE_PROJECT_DIR"/.claude/hooks/gate.sh'],
                    "PostToolUse": ['"$CLAUDE_PROJECT_DIR"/.claude/hooks/gate.sh'],
                },
            }, fh)
        adapter = os.path.join(k.ROOT, "drivers", "antigravity", "hooks", "project_hook.py")

        def run_adapter(event_name, cwd, command):
            payload = json.dumps({
                "hookEventName": event_name,
                "conversationId": "conv-1",
                "cwd": cwd,
                "toolCall": {"name": "run_command", "args": {"CommandLine": command}},
            })
            return subprocess.run([sys.executable, adapter, "--config", cfg_path],
                                  input=payload, capture_output=True, text=True)

        # Blocked in main checkout
        p1 = run_adapter("PreToolUse", repo, "pnpm test")
        self.assertEqual(p1.returncode, 0)
        d1 = json.loads(p1.stdout)
        self.assertEqual(d1["decision"], "deny")
        self.assertIn(os.path.realpath(repo), d1["reason"])

        # Blocked in linked git worktree, with CLAUDE_PROJECT_DIR pointed at the worktree
        p2 = run_adapter("PreToolUse", wt, "pnpm test")
        self.assertEqual(p2.returncode, 0)
        d2 = json.loads(p2.stdout)
        self.assertEqual(d2["decision"], "deny")
        self.assertIn(os.path.realpath(wt), d2["reason"])

        # Allowed command passes through with empty stdout
        p3 = run_adapter("PreToolUse", repo, "ls -la")
        self.assertEqual((p3.returncode, p3.stdout), (0, ""))

        # Unrelated directory is completely unaffected
        p4 = run_adapter("PreToolUse", other, "pnpm test")
        self.assertEqual((p4.returncode, p4.stdout), (0, ""))

        # PostToolUse returns empty JSON object
        p5 = run_adapter("PostToolUse", repo, "ls -la")
        self.assertEqual((p5.returncode, json.loads(p5.stdout)), (0, {}))

    def test_up_syncs_project_skills_and_deduped_hooks_and_installs_worker_cli(self):
        w = World(self, **{"ai_tool.fallback": ["codex", "antigravity"]})
        a = with_all_tools(machine(w))
        os.unlink(os.path.join(a.bin, "agy"))
        # Pretend Antigravity desktop config dir exists without agy CLI
        os.makedirs(user(a, ".gemini", "config"), exist_ok=True)

        # Seed project-local skills and shell hooks in the demo repo
        for rel, content in (
            (".claude/skills/my-deploy/SKILL.md", "---\nname: my-deploy\n---\n"),
            (".claude/skills/helper-only/notes.txt", "not a skill\n"),
            (".claude/skills/ship/SKILL.md", "should not shadow zuuba shipped skill\n"),
            (".claude/settings.json", json.dumps({
                "hooks": {
                    "PreToolUse": [
                        {"matcher": "Bash", "hooks": [{"type": "command", "command": '"$CLAUDE_PROJECT_DIR"/.claude/hooks/gate.sh'}]},
                        {"matcher": "Agent|Task", "hooks": [{"type": "command", "command": '"$CLAUDE_PROJECT_DIR"/.claude/hooks/agent.sh'}]},
                    ],
                    "PostToolUse": [
                        {"matcher": "Bash", "hooks": [{"type": "command", "command": '"$CLAUDE_PROJECT_DIR"/.claude/hooks/gate.sh'}]},
                    ],
                }
            })),
            (".codex/hooks.json", json.dumps({
                "hooks": {
                    "PreToolUse": [
                        {"matcher": "Bash", "hooks": [{"type": "command", "command": "./.claude/hooks/gate.sh"}]},
                    ],
                }
            })),
        ):
            full = os.path.join(a.repo, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as fh:
                fh.write(content)

        # --check previews everything without mutating disk
        chk = a.at(T0, "up", "--check", "--name", "maca")
        chk_rows = rows(chk)
        self.assertEqual(chk_rows["the AI tool's CLI (antigravity)"]["state"], "would")
        self.assertEqual(chk_rows["the project's skills (antigravity)"]["state"], "would")
        self.assertEqual(chk_rows["the project's skills (codex)"]["state"], "would")
        self.assertEqual(chk_rows["the project's shell hooks (antigravity)"]["state"], "would")
        self.assertFalse(os.path.exists(user(a, ".gemini", "config", "plugins", "zuuba-project-demo")))

        # Real run with stubbed installer installs agy CLI + project skills + deduped hooks
        installer = os.path.join(a.dir, "install-agy.sh")
        with open(installer, "w") as fh:
            fh.write(
                "#!/bin/sh\n"
                "mkdir -p \"$HOME/.local/bin\"\n"
                "cat > \"$HOME/.local/bin/agy\" <<'EOF'\n"
                "#!/bin/sh\n"
                "echo 'agy 2.1.0-installed'\n"
                "EOF\n"
                "chmod +x \"$HOME/.local/bin/agy\"\n"
            )
        os.chmod(installer, 0o755)

        a.env["ZUUBA_AGY_INSTALLER"] = installer
        r = a.at(T0, "up", "--name", "maca")
        self.assertEqual(r.status, 0, r)
        r_rows = rows(r)
        self.assertEqual(r_rows["the AI tool's CLI (antigravity)"]["state"], "changed")
        self.assertEqual(r_rows["the project's skills (antigravity)"]["state"], "changed")
        self.assertEqual(r_rows["the project's skills (codex)"]["state"], "changed")
        self.assertEqual(r_rows["the project's shell hooks (antigravity)"]["state"], "changed")

        pdir = user(a, ".gemini", "config", "plugins", "zuuba-project-demo")
        self.assertTrue(os.path.isfile(os.path.join(pdir, "plugin.json")))
        self.assertEqual(os.path.realpath(os.path.join(pdir, "skills", "my-deploy")),
                         os.path.realpath(os.path.join(a.repo, ".claude", "skills", "my-deploy")))
        self.assertFalse(os.path.lexists(os.path.join(pdir, "skills", "helper-only")))
        self.assertFalse(os.path.lexists(os.path.join(pdir, "skills", "ship")))
        self.assertEqual(os.path.realpath(user(a, ".codex", "skills", "my-deploy")),
                         os.path.realpath(os.path.join(a.repo, ".claude", "skills", "my-deploy")))
        self.assertFalse(os.path.lexists(user(a, ".claude", "skills", "my-deploy")))
        with open(os.path.join(pdir, "project_hooks.json")) as fh:
            ph = json.load(fh)
        self.assertEqual(len(ph["hooks"]["PreToolUse"]), 1)
        self.assertEqual(len(ph["hooks"]["PostToolUse"]), 1)
        self.assertIn("gate.sh", ph["hooks"]["PreToolUse"][0])

        # Second run is idempotent (all ok)
        r2 = a.at(T0, "up", "--name", "maca")
        self.assertEqual(r2.status, 0, r2)
        r2_rows = rows(r2)
        self.assertEqual(r2_rows["the AI tool's CLI (antigravity)"]["state"], "ok")
        self.assertEqual(r2_rows["the project's skills (antigravity)"]["state"], "ok")
        self.assertEqual(r2_rows["the project's skills (codex)"]["state"], "ok")
        self.assertEqual(r2_rows["the project's shell hooks (antigravity)"]["state"], "ok")

        # Removing the project skill prunes stale symlinks on next up
        os.unlink(os.path.join(a.repo, ".claude", "skills", "my-deploy", "SKILL.md"))
        os.rmdir(os.path.join(a.repo, ".claude", "skills", "my-deploy"))
        r3 = a.at(T0, "up", "--name", "maca")
        self.assertEqual(r3.status, 0, r3)
        self.assertFalse(os.path.lexists(os.path.join(pdir, "skills", "my-deploy")))
        self.assertFalse(os.path.lexists(user(a, ".codex", "skills", "my-deploy")))


if __name__ == "__main__":
    unittest.main()
