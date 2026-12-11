"""Staged mode: job resolution, off-is-unchanged proof, tools in use, failover,
`zuuba stages`, and an end-to-end three-stage order.

Every test runs on a sealed temporary machine with stand-in tools, never
reaching the real home folder or real AI tool binaries.

  python3 -m unittest discover -s engine -p 'test_stages.py'
"""

import json
import os
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import profilestore  # noqa: E402
import testkit as k  # noqa: E402
from test_drivers_multi import with_all_tools  # noqa: E402
from test_engine import said  # noqa: E402
from test_review import BIG, HEAD, change  # noqa: E402
from test_up import machine, rows, stand_ins, user  # noqa: E402
from testkit import T0, World, git, sandbox  # noqa: E402


def staged_box(case, **changes):
    """One sealed sandbox machine with all three stand-in AI tools."""
    return with_all_tools(stand_ins(sandbox(case, **changes)))


def read_log(box, filename):
    path = os.path.join(box.dir, filename)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


STAGES_BASE = {
    "on": True,
    "plan": {"driver": "codex", "model": "gpt-6.2-astra", "effort": "high"},
    "build": {"driver": "antigravity", "model": "gemini-4-neon", "effort": "medium"},
    "review": {"driver": "claude-code", "model": "opus", "effort": "xhigh"},
}

STAGES_WITH_HARD = {
    "on": True,
    "plan": {"driver": "codex", "model": "gpt-6.2-astra", "effort": "high"},
    "build": {
        "driver": "antigravity",
        "model": "gemini-4-neon",
        "effort": "medium",
        "hard": {"driver": "antigravity", "model": "gemini-4-neon", "effort": "high"},
    },
    "review": {"driver": "claude-code", "model": "opus", "effort": "xhigh"},
}

STAGES_OFF = dict(STAGES_WITH_HARD, on=False)

# Expected resolution table listed by hand on purpose (testing rulebook):
# each row is (resolved_driver, model, effort, advisor, source).
EXPECTED_OFF = {
    "manager":     ("claude-code", "opus",   "medium", None, "jobs.manager"),
    "plan":        ("claude-code", "opus",   "xhigh",  None, "jobs.plan"),
    "research":    ("claude-code", "opus",   "high",   None, "jobs.research"),
    "build":       ("claude-code", "opus",   "high",   None, "jobs.build"),
    "build_small": ("claude-code", "opus",   "high",   None, "jobs.build"),
    "build_hard":  ("claude-code", "opus",   "high",   None, "jobs.build"),
    "review":      ("claude-code", "opus",   "xhigh",  None, "jobs.review"),
    "fix":         ("claude-code", "opus",   "high",   None, "jobs.build"),
    "procedure":   ("claude-code", "sonnet", "high",   None, "jobs.procedure"),
    "log_reading": ("claude-code", "haiku",  "medium", None, "jobs.log_reading"),
    "relay":       ("claude-code", "sonnet", "high",   None, "jobs.procedure"),
}

EXPECTED_ON_NO_HARD = {
    "manager":     ("claude-code", "opus",          "medium", None, "jobs.manager"),
    "plan":        ("codex",       "gpt-6.2-astra", "high",   None, "stages.plan"),
    "research":    ("codex",       "gpt-6.2-astra", "high",   None, "stages.plan"),
    "build":       ("antigravity", "gemini-4-neon", "medium", None, "stages.build"),
    "build_small": ("antigravity", "gemini-4-neon", "medium", None, "stages.build"),
    "build_hard":  ("antigravity", "gemini-4-neon", "medium", None, "stages.build"),
    "review":      ("claude-code", "opus",          "xhigh",  None, "stages.review"),
    "fix":         ("claude-code", "opus",          "xhigh",  None, "stages.review"),
    "procedure":   ("claude-code", "sonnet",        "high",   None, "jobs.procedure"),
    "log_reading": ("claude-code", "haiku",         "medium", None, "jobs.log_reading"),
    "relay":       ("claude-code", "sonnet",        "high",   None, "jobs.procedure"),
}

EXPECTED_ON_WITH_HARD = dict(
    EXPECTED_ON_NO_HARD,
    build_hard=("antigravity", "gemini-4-neon", "high", None, "stages.build.hard"),
)

# Spawnable kinds: (kind, --job, --size)
SPAWN_CASES = (
    ("plan",        "plan",        "standard"),
    ("research",    "research",    "standard"),
    ("build",       "build",       "standard"),
    ("build_small", "build",       "small"),
    ("build_hard",  "build",       "hard"),
    ("review",      "review",      "standard"),
    ("fix",         "fix",         "standard"),
    ("procedure",   "procedure",   "standard"),
    ("log_reading", "log_reading", "standard"),
)

DRIVER_LOGS = {"claude-code": "calls.log", "codex": "codex.log", "antigravity": "agy.log"}


def row_tuple(row):
    return (row["resolved_driver"], row["model"], row["effort"], row["advisor"], row["source"])


class Resolution(unittest.TestCase):
    def _check_context_table(self, box, expected):
        r = box.run("context")
        self.assertEqual((r.status, r.json["ok"]), (0, True), r)
        jobs = r.json["jobs"]
        self.assertEqual(set(jobs), set(expected))
        for kind, want in expected.items():
            self.assertEqual(row_tuple(jobs[kind]), want, kind)
        return r.json

    def _check_spawns(self, box, expected, prefix):
        brief = box.brief()
        for idx, (kind, job_arg, size_arg) in enumerate(SPAWN_CASES, 1):
            want_driver, want_model, want_effort, want_advisor, _want_source = expected[kind]
            log_file = DRIVER_LOGS[want_driver]
            before = len(read_log(box, log_file))
            name = "demo-w-%s-%d" % (prefix, idx)
            argv = ["spawn", name, "--brief", brief, "--job", job_arg]
            if size_arg != "standard":
                argv += ["--size", size_arg]
            sp = box.run(*argv)
            self.assertEqual((sp.status, sp.json["ok"], sp.json["spawned"]), (0, True, True), (kind, sp))
            self.assertEqual(
                (sp.json["job"], sp.json["driver"], sp.json["model"], sp.json["effort"], sp.json["advisor"]),
                (kind, want_driver, want_model, want_effort, want_advisor),
                kind,
            )
            after_rows = read_log(box, log_file)[before:]
            self.assertTrue(after_rows, "%s did not call %s" % (kind, log_file))
            if want_driver == "claude-code":
                starts = [c for c in after_rows if "--bg" in c]
                self.assertEqual(len(starts), 1, (kind, after_rows))
                self.assertEqual(starts[0][starts[0].index("--model") + 1], want_model, kind)
                if want_effort is None:
                    self.assertNotIn("--effort", starts[0], kind)
                else:
                    self.assertEqual(starts[0][starts[0].index("--effort") + 1], want_effort, kind)
                if want_advisor is None:
                    self.assertNotIn("--advisor", starts[0], kind)
            elif want_driver == "codex":
                starts = [c for c in after_rows if c[:1] == ["exec"]]
                self.assertEqual(len(starts), 1, (kind, after_rows))
                self.assertEqual(starts[0][starts[0].index("-m") + 1], want_model, kind)
                if want_effort is None:
                    self.assertFalse(any("model_reasoning_effort" in a for a in starts[0]), kind)
                else:
                    self.assertIn('model_reasoning_effort="%s"' % want_effort, starts[0], kind)
            elif want_driver == "antigravity":
                starts = [c for c in after_rows if "--model" in c]
                self.assertEqual(len(starts), 1, (kind, after_rows))
                self.assertEqual(starts[0][starts[0].index("--model") + 1], want_model, kind)
                if want_effort is None:
                    self.assertNotIn("--effort", starts[0], kind)
                else:
                    self.assertEqual(starts[0][starts[0].index("--effort") + 1], want_effort, kind)
            self.assertTrue(box.run("stop", name).json["stopped"], name)

    def test_columns_a_b_and_c_in_context_and_spawn(self):
        # Column A: stages absent, then stages present with on: false.
        box = staged_box(self)
        ctx_absent = self._check_context_table(box, EXPECTED_OFF)
        self.assertEqual(ctx_absent["stages"], {"on": False, "plan": None, "build": None, "review": None})
        box.set(**{"ai_tool.stages": STAGES_OFF})
        ctx_off = self._check_context_table(box, EXPECTED_OFF)
        self.assertEqual(ctx_off["stages"], {
            "on": False,
            "plan": STAGES_OFF["plan"],
            "build": STAGES_OFF["build"],
            "review": STAGES_OFF["review"],
        })
        # Off with explicit jobs.fix uses jobs.fix instead of falling back to build.
        box.set(**{"ai_tool.jobs.fix": {"model": "sonnet", "effort": "medium"}})
        ctx_fix = box.run("context").json
        self.assertEqual(row_tuple(ctx_fix["jobs"]["fix"]), ("claude-code", "sonnet", "medium", None, "jobs.fix"))

        # Column B: staged mode on, no build.hard.
        box.set(**{"ai_tool.stages": STAGES_BASE})
        ctx_b = self._check_context_table(box, EXPECTED_ON_NO_HARD)
        self.assertEqual(ctx_b["stages"], {
            "on": True,
            "plan": STAGES_BASE["plan"],
            "build": STAGES_BASE["build"],
            "review": STAGES_BASE["review"],
        })
        self._check_spawns(box, EXPECTED_ON_NO_HARD, "colb")

        # Column C: staged mode on, with build.hard.
        box.set(**{"ai_tool.stages": STAGES_WITH_HARD})
        self._check_context_table(box, EXPECTED_ON_WITH_HARD)
        self._check_spawns(box, EXPECTED_ON_WITH_HARD, "colc")

    def test_staged_mode_ignores_jobs_overrides_and_advisors_and_allows_no_effort(self):
        stages_no_effort = {
            "on": True,
            "plan": {"driver": "codex", "model": "gpt-6.2-astra"},
            "build": {"driver": "antigravity", "model": "gemini-4-neon"},
            "review": {"driver": "claude-code", "model": "opus"},
        }
        box = staged_box(self, **{
            "ai_tool.jobs.build_small": {"model": "sonnet", "effort": "low", "advisor": "opus"},
            "ai_tool.jobs.build_hard": {"model": "opus", "effort": "xhigh", "advisor": "fable"},
            "ai_tool.jobs.fix": {"model": "sonnet", "effort": "low", "advisor": "opus"},
            "ai_tool.jobs.review": {"model": "opus", "effort": "high", "advisor": "fable"},
            "ai_tool.stages": stages_no_effort,
        })
        jobs = box.run("context").json["jobs"]
        for kind, driver, model, source in (
            ("plan", "codex", "gpt-6.2-astra", "stages.plan"),
            ("build_small", "antigravity", "gemini-4-neon", "stages.build"),
            ("build_hard", "antigravity", "gemini-4-neon", "stages.build"),
            ("review", "claude-code", "opus", "stages.review"),
            ("fix", "claude-code", "opus", "stages.review"),
        ):
            self.assertEqual(row_tuple(jobs[kind]), (driver, model, None, None, source), kind)
        # Spawning a stage with no effort passes no --effort and no --advisor.
        before = len(box.bg_calls())
        sp = box.run("spawn", "demo-w-1-rev", "--brief", box.brief(), "--job", "review")
        self.assertEqual((sp.status, sp.json["ok"], sp.json["effort"], sp.json["advisor"]), (0, True, None, None), sp)
        call = box.bg_calls()[before]
        self.assertNotIn("--effort", call)
        self.assertNotIn("--advisor", call)
        self.assertTrue(box.run("stop", "demo-w-1-rev").json["stopped"])


class OffIsUnchanged(unittest.TestCase):
    def test_spawns_and_engine_queries_are_identical_with_stages_off(self):
        box = staged_box(self)
        brief = box.brief()

        # 1. Every spawnable kind produces the exact same start arguments and answer fields.
        for idx, (kind, job_arg, size_arg) in enumerate(SPAWN_CASES, 1):
            name = "demo-w-off-%d" % idx
            argv = ["spawn", name, "--brief", brief, "--job", job_arg]
            if size_arg != "standard":
                argv += ["--size", size_arg]

            box.set()
            b1 = len(box.bg_calls())
            sp1 = box.run(*argv)
            self.assertEqual((sp1.status, sp1.json["ok"]), (0, True), (kind, sp1))
            call1 = box.bg_calls()[b1:]
            self.assertEqual(len(call1), 1, kind)
            self.assertTrue(box.run("stop", name).json["stopped"])

            box.set(**{"ai_tool.stages": STAGES_OFF})
            b2 = len(box.bg_calls())
            sp2 = box.run(*argv)
            self.assertEqual((sp2.status, sp2.json["ok"]), (0, True), (kind, sp2))
            call2 = box.bg_calls()[b2:]
            self.assertEqual(len(call2), 1, kind)
            self.assertTrue(box.run("stop", name).json["stopped"])

            self.assertEqual(call1, call2, kind)
            for field in ("driver", "model", "effort", "advisor", "job"):
                self.assertEqual(sp1.json[field], sp2.json[field], (kind, field))

        # Neither codex nor antigravity was touched by any spawn when off.
        self.assertEqual(read_log(box, "codex.log"), [])
        self.assertEqual(read_log(box, "agy.log"), [])

        # 2. Pre-existing keys of context and answers of load/pending/budget/sessions/provider status match,
        # and ai_driver_names() does not query codex or antigravity while stages.on is false.
        # Giving all three tools by_driver caps makes provider status walk ctx.ai_drivers() via spend_by_driver:
        # if stage drivers leaked into ai_driver_names() when off, codex and antigravity would appear in by_driver_used_m.
        caps = {"claude-code": 100, "codex": 100, "antigravity": 100}
        box.set(**{"budget.ai.by_driver": caps})
        ctx_none = box.at(T0, "context").json
        queries_none = {
            "load": box.at(T0, "load").json,
            "pending": box.at(T0, "pending").json,
            "budget": box.at(T0, "budget").json,
            "sessions": box.at(T0, "sessions", "--local").json,
            "provider": box.at(T0, "provider", "status").json,
        }

        box.set(**{"budget.ai.by_driver": caps, "ai_tool.stages": STAGES_OFF})
        ctx_off = box.at(T0, "context").json
        queries_off = {
            "load": box.at(T0, "load").json,
            "pending": box.at(T0, "pending").json,
            "budget": box.at(T0, "budget").json,
            "sessions": box.at(T0, "sessions", "--local").json,
            "provider": box.at(T0, "provider", "status").json,
        }

        self.assertEqual(queries_none, queries_off)
        self.assertEqual(set(queries_off["provider"]["by_driver_used_m"]), {"claude-code"})

        for key in ("ok", "project", "slug", "machine", "role", "checkout", "home",
                    "profile_source", "main_branch", "tool_guide", "rulebooks", "names"):
            self.assertEqual(ctx_none[key], ctx_off[key], key)
        self.assertEqual(set(ctx_none["jobs"]), set(ctx_off["jobs"]))
        for kind in ctx_none["jobs"]:
            r1, r2 = ctx_none["jobs"][kind], ctx_off["jobs"][kind]
            for field in ("model", "effort", "advisor"):
                self.assertEqual(r1[field], r2[field], (kind, field))
            self.assertEqual("driver" in r1, "driver" in r2, kind)

    def test_up_check_rows_are_identical_with_stages_off(self):
        w_none = World(self)
        a_none = with_all_tools(machine(w_none))
        r_none = a_none.at(T0, "up", "--name", "maca", "--check")
        self.assertEqual(r_none.status, 0, r_none)

        w_off = World(self, **{"ai_tool.stages": STAGES_OFF})
        a_off = with_all_tools(machine(w_off))
        r_off = a_off.at(T0, "up", "--name", "maca", "--check")
        self.assertEqual(r_off.status, 0, r_off)

        def normalize(result):
            return [(s["step"], s["what"], s["state"]) for s in result.json["steps"]]

        self.assertEqual(normalize(r_none), normalize(r_off))
        self.assertNotIn("the AI tool (codex)", rows(r_off, "tools"))
        self.assertNotIn("the AI tool's CLI (antigravity)", rows(r_off, "tools"))


class DriversInUse(unittest.TestCase):
    def test_stage_drivers_are_counted_by_load_pending_budget_up_and_tools(self):
        # Put codex on plan and antigravity only on build.hard (no jobs override names either),
        # so both regular stages and build.hard are proven to enter every driver enumeration.
        stages = {
            "on": True,
            "plan": {"driver": "codex", "model": "gpt-6.2-astra", "effort": "high"},
            "build": {
                "driver": "claude-code",
                "model": "opus",
                "effort": "high",
                "hard": {"driver": "antigravity", "model": "gemini-4-neon", "effort": "high"},
            },
            "review": {"driver": "claude-code", "model": "opus", "effort": "xhigh"},
        }
        w = World(self, **{
            "ai_tool.stages": stages,
            "budget.ai.by_driver": {"claude-code": 100, "codex": 100, "antigravity": 100},
        })
        a = with_all_tools(machine(w))
        a.is_machine("maca")

        # Before any spawn (so workers.json is empty), ai_driver_names() already includes codex and build.hard's
        # antigravity: provider status walks ctx.ai_drivers() through spend_by_driver and reports all three.
        st_before = a.at(T0, "provider", "status")
        self.assertEqual((st_before.status, st_before.json["ok"]), (0, True), st_before)
        self.assertEqual(set(st_before.json["by_driver_used_m"]), {"claude-code", "codex", "antigravity"})

        # `up --check` includes worker readiness rows for both non-primary stage tools.
        up_r = a.at(T0, "up", "--name", "maca", "--check")
        self.assertEqual(up_r.status, 0, up_r)
        tool_rows = rows(up_r, "tools")
        self.assertIn("the AI tool (codex)", tool_rows)
        self.assertIn("the AI tool's CLI (antigravity)", tool_rows)

        # `tools` shows project_profile.stages and per-model efforts where declared.
        tl = a.run("tools")
        self.assertEqual((tl.status, tl.json["ok"]), (0, True), tl)
        self.assertEqual(tl.json["project_profile"]["stages"], stages)
        self.assertEqual(tl.json["tools"]["antigravity"]["model_efforts"], {
            "gemini-4-neon": ["low", "medium", "high", "xhigh"],
            "gemini-4-hydrogen": ["low", "medium", "high", "xhigh"],
            "gemini-4-carbon": ["low", "medium", "high"],
        })
        self.assertIsNone(tl.json["tools"]["claude-code"]["model_efforts"])
        self.assertIsNone(tl.json["tools"]["codex"]["model_efforts"])

        # Spawn one worker on codex (plan) and one on antigravity (build --size hard).
        r1 = a.run("spawn", "demo-w-1-plan", "--brief", a.brief(), "--job", "plan")
        self.assertEqual((r1.status, r1.json["ok"], r1.json["driver"]), (0, True, "codex"), r1)
        r2 = a.run("spawn", "demo-w-2-hard", "--brief", a.brief(), "--job", "build", "--size", "hard")
        self.assertEqual((r2.status, r2.json["ok"], r2.json["driver"]), (0, True, "antigravity"), r2)

        time.sleep(0.25)
        load = a.run("load")
        self.assertEqual(sorted(x["name"] for x in load.json["workers"]), ["demo-w-1-plan", "demo-w-2-hard"])
        pend = a.run("pending")
        by_name = {x["name"]: x["ask"]["text"] for x in pend.json["waiting"]}
        self.assertIn("Codex verdict: MERGE", by_name.get("demo-w-1-plan", ""))
        self.assertIn("Antigravity triage: all clear", by_name.get("demo-w-2-hard", ""))
        bud = a.run("budget")
        self.assertGreater(bud.json["day_used_m"], 0.3)
        self.assertEqual(sorted(x["name"] for x in bud.json["sessions"]), ["demo-w-1-plan", "demo-w-2-hard"])

        self.assertTrue(a.run("stop", "demo-w-1-plan").json["stopped"])
        self.assertTrue(a.run("stop", "demo-w-2-hard").json["stopped"])


class ProvidersAndFailover(unittest.TestCase):
    def test_provider_override_and_cooldown_failover_apply_to_stage_workers(self):
        w = World(self, **{"ai_tool.stages": STAGES_BASE, "ai_tool.fallback": ["codex"]})
        a = with_all_tools(stand_ins(w.machine("maca")))

        # Live provider override beats the build stage's antigravity setting and uses codex's DEFAULT_JOBS["build"].
        use = a.run("provider", "use", "codex")
        self.assertEqual((use.status, use.json["override"]), (0, "codex"), use)
        sp1 = a.run("spawn", "demo-w-1-ovr", "--brief", a.brief(), "--job", "build")
        self.assertEqual(
            (sp1.status, sp1.json["ok"], sp1.json["driver"], sp1.json["model"], sp1.json["effort"]),
            (0, True, "codex", "gpt-6.2-sol", "high"),
            sp1,
        )
        self.assertTrue(a.run("stop", "demo-w-1-ovr").json["stopped"])

        # Returning to auto puts build back on the antigravity stage.
        auto = a.run("provider", "auto")
        self.assertIsNone(auto.json["override"])
        sp2 = a.run("spawn", "demo-w-2-stg", "--brief", a.brief(), "--job", "build")
        self.assertEqual(
            (sp2.status, sp2.json["ok"], sp2.json["driver"], sp2.json["model"], sp2.json["effort"]),
            (0, True, "antigravity", "gemini-4-neon", "medium"),
            sp2,
        )
        self.assertTrue(a.run("stop", "demo-w-2-stg").json["stopped"])

        # Cooling down the review stage's tool fails a `fix` worker over to fallback codex with DEFAULT_JOBS["build"].
        cd = a.run("provider", "cooldown", "claude-code", "--minutes", "30", "--reason", "limit")
        self.assertIn("claude-code", cd.json["cooldowns"])
        sp3 = a.run("spawn", "demo-w-3-fix", "--brief", a.brief(), "--job", "fix")
        self.assertEqual(
            (sp3.status, sp3.json["ok"], sp3.json["driver"], sp3.json["model"],
             sp3.json["effort"], sp3.json.get("switched_from")),
            (0, True, "codex", "gpt-6.2-sol", "high", "claude-code"),
            sp3,
        )
        self.assertTrue(a.run("stop", "demo-w-3-fix").json["stopped"])


def origin_tip(world):
    return subprocess.run(["git", "--git-dir", world.origin, "rev-parse", "main"],
                          capture_output=True, text=True, check=True).stdout.strip()


def origin_log(world):
    return subprocess.run(["git", "--git-dir", world.origin, "log", "-1", "--format=%an|%s", "main"],
                          capture_output=True, text=True, check=True).stdout.strip()


def origin_profile(world):
    return json.loads(subprocess.run(["git", "--git-dir", world.origin, "show", "main:.zuuba/profile.json"],
                                     capture_output=True, text=True, check=True).stdout)


def write_codex_catalog(box, models):
    cache_path = user(box, ".codex", "models_cache.json")
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    with open(cache_path, "w", encoding="utf-8") as fh:
        json.dump({"models": models}, fh)


def wait_for_finished(case, box, name, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        peek = box.run("pending", "--peek")
        if peek.status == 0 and any(w["name"] == name for w in peek.json.get("waiting", ())):
            return
        time.sleep(0.05)
    case.fail("timed out waiting for %s to appear in pending" % name)


class StagesCommand(unittest.TestCase):
    def test_status_shape_null_stages_covers_drivers_and_why_not_order(self):
        # 1. No stages block: all three stages null, empty drivers, why_not lists all three missing in order.
        box = staged_box(self)
        st = box.run("stages")
        self.assertEqual((st.status, st.json["ok"]), (0, True), st)
        self.assertEqual(
            set(st.json),
            {"ok", "on", "stages", "drivers", "override", "cooldowns", "effective_by_job", "can_switch_on", "why_not"},
        )
        self.assertFalse(st.json["on"])
        self.assertEqual(st.json["stages"], {"plan": None, "build": None, "review": None})
        self.assertEqual(st.json["drivers"], {})
        self.assertIsNone(st.json["override"])
        self.assertEqual(st.json["cooldowns"], {})
        self.assertEqual(st.json["effective_by_job"], {
            "plan": "claude-code", "research": "claude-code",
            "build": "claude-code", "build_small": "claude-code", "build_hard": "claude-code",
            "review": "claude-code", "fix": "claude-code",
        })
        self.assertFalse(st.json["can_switch_on"])
        self.assertEqual(st.json["why_not"], ["plan is not set", "build is not set", "review is not set"])
        # Explicit `stages status` returns the exact same answer.
        self.assertEqual(box.run("stages", "status").json, st.json)

        # 2. Partial stages with missing stage + bad effort + unready tool: verify why_not order and covers without hard.
        os.unlink(os.path.join(box.bin, "agy"))
        box.set(**{"ai_tool.stages": {
            "on": False,
            "build": {"driver": "antigravity", "model": "gemini-4-carbon", "effort": "xhigh"},
        }})
        part = box.run("stages").json
        self.assertIsNone(part["stages"]["plan"])
        self.assertIsNone(part["stages"]["review"])
        self.assertIsNone(part["stages"]["build"]["hard"])
        self.assertEqual(part["stages"]["build"]["covers"], ["build", "build_small", "build_hard"])
        self.assertEqual(list(part["drivers"]), ["antigravity"])
        self.assertFalse(part["drivers"]["antigravity"]["ready"])
        self.assertFalse(part["can_switch_on"])
        # Order: missing stages first (plan, review), then problems (build effort), then unready tools (build).
        self.assertEqual(len(part["why_not"]), 4, part["why_not"])
        self.assertEqual(part["why_not"][:2], ["plan is not set", "review is not set"])
        self.assertRegex(part["why_not"][2], r"^build: gemini-4-carbon on antigravity takes the efforts low, medium, high, not xhigh$")
        self.assertRegex(part["why_not"][3], r"^build: antigravity is not ready to run workers on this machine: ")

        # 3. Full stages with build.hard and no effort on plan: verify covers split, drivers includes hard, override/cooldown.
        with_all_tools(box)
        box.set(**{
            "ai_tool.fallback": ["codex"],
            "ai_tool.stages": {
                "on": True,
                "plan": {"driver": "codex", "model": "gpt-6.2-astra"},
                "build": {
                    "driver": "claude-code",
                    "model": "opus",
                    "effort": "high",
                    "hard": {"driver": "antigravity", "model": "gemini-4-neon", "effort": "high"},
                },
                "review": {"driver": "claude-code", "model": "opus", "effort": "xhigh"},
            },
        })
        full = box.run("stages").json
        self.assertTrue(full["on"])
        self.assertTrue(full["can_switch_on"])
        self.assertEqual(full["why_not"], [])
        self.assertIsNone(full["stages"]["plan"]["effort"])
        self.assertEqual(full["stages"]["plan"]["covers"], ["plan", "research"])
        self.assertEqual(full["stages"]["build"]["covers"], ["build", "build_small"])
        self.assertEqual(full["stages"]["build"]["hard"]["covers"], ["build_hard"])
        self.assertEqual(full["stages"]["review"]["covers"], ["review", "fix"])
        self.assertEqual(set(full["drivers"]), {"codex", "claude-code", "antigravity"})
        self.assertTrue(all(v["ready"] for v in full["drivers"].values()))
        self.assertEqual(full["effective_by_job"], {
            "plan": "codex", "research": "codex",
            "build": "claude-code", "build_small": "claude-code", "build_hard": "antigravity",
            "review": "claude-code", "fix": "claude-code",
        })
        # Provider override and cooldown show up in status and effective_by_job.
        box.run("provider", "use", "codex")
        ovr = box.run("stages").json
        self.assertEqual(ovr["override"], "codex")
        self.assertTrue(all(v == "codex" for v in ovr["effective_by_job"].values()))
        box.run("provider", "auto")
        box.run("provider", "cooldown", "antigravity", "--minutes", "30", "--reason", "limit")
        cd = box.run("stages").json
        self.assertIn("antigravity", cd["cooldowns"])
        self.assertEqual(cd["effective_by_job"]["build_hard"], "codex")

    def test_set_clear_on_and_off_save_to_main_keep_checkout_clean_and_sync_machines(self):
        w = World(self)
        a = with_all_tools(stand_ins(w.machine("maca")))
        b = with_all_tools(stand_ins(w.machine("macb")))
        with open(os.path.join(a.repo, "wip.txt"), "w", encoding="utf-8") as fh:
            fh.write("someone's uncommitted work\n")
        head = git(a.repo, "rev-parse", "HEAD")

        # Off when no stages block saves nothing and leaves origin untouched.
        tip0 = origin_tip(w)
        off0 = a.run("stages", "off")
        self.assertEqual((off0.status, off0.json["ok"], off0.json["saved"], off0.json["changed"]), (0, True, True, False), off0)
        self.assertEqual(origin_tip(w), tip0)

        # Clear build-hard when absent saves nothing.
        clr0 = a.run("stages", "clear", "build-hard")
        self.assertEqual((clr0.status, clr0.json["ok"], clr0.json["saved"], clr0.json["changed"]), (0, True, True, False), clr0)
        self.assertEqual(origin_tip(w), tip0)

        # First `set` creates stages with on: false, commits once by Zuuba with exact subject, leaves checkout untouched.
        r_build = a.run("stages", "set", "build", "--driver", "codex", "--model", "gpt-6.2-sol", "--effort", "high")
        self.assertEqual((r_build.status, r_build.json["ok"], r_build.json["saved"], r_build.json["changed"]), (0, True, True, True), r_build)
        self.assertEqual(origin_log(w), "Zuuba|zuuba: staged mode, build stage -> codex gpt-6.2-sol high (the user's order)")
        self.assertEqual(r_build.json["commit"], origin_tip(w))
        self.assertFalse(r_build.json["on"])
        self.assertEqual(r_build.json["stages"]["build"]["driver"], "codex")
        self.assertEqual(git(a.repo, "rev-parse", "HEAD"), head)
        self.assertEqual(git(a.repo, "status", "--porcelain"), "?? wip.txt")

        # Repeat exact same set changes nothing on origin.
        tip1 = origin_tip(w)
        rep = a.run("stages", "set", "build", "--driver", "codex", "--model", "gpt-6.2-sol", "--effort", "high")
        self.assertEqual((rep.status, rep.json["ok"], rep.json["saved"], rep.json["changed"]), (0, True, True, False), rep)
        self.assertEqual(origin_tip(w), tip1)

        # Set build-hard, then re-set build without --effort: build.hard is kept and build.effort is removed.
        r_hard = a.run("stages", "set", "build-hard", "--driver", "antigravity", "--model", "gemini-4-neon", "--effort", "high")
        self.assertEqual((r_hard.status, r_hard.json["saved"], r_hard.json["changed"]), (0, True, True), r_hard)
        self.assertEqual(origin_log(w), "Zuuba|zuuba: staged mode, hard building -> antigravity gemini-4-neon high (the user's order)")
        self.assertEqual(r_hard.json["stages"]["build"]["covers"], ["build", "build_small"])
        self.assertEqual(r_hard.json["stages"]["build"]["hard"]["driver"], "antigravity")

        # Re-setting build-hard without --effort removes effort from build.hard.
        r_hard_no_eff = a.run("stages", "set", "build-hard", "--driver", "antigravity", "--model", "gemini-4-neon")
        self.assertEqual((r_hard_no_eff.status, r_hard_no_eff.json["saved"], r_hard_no_eff.json["changed"]), (0, True, True), r_hard_no_eff)
        self.assertEqual(origin_log(w), "Zuuba|zuuba: staged mode, hard building -> antigravity gemini-4-neon (the user's order)")
        self.assertIsNone(r_hard_no_eff.json["stages"]["build"]["hard"]["effort"])
        self.assertNotIn("effort", origin_profile(w)["ai_tool"]["stages"]["build"]["hard"])

        r_no_eff = a.run("stages", "set", "build", "--driver", "codex", "--model", "gpt-6.2-sol")
        self.assertEqual((r_no_eff.status, r_no_eff.json["saved"], r_no_eff.json["changed"]), (0, True, True), r_no_eff)
        self.assertEqual(origin_log(w), "Zuuba|zuuba: staged mode, build stage -> codex gpt-6.2-sol (the user's order)")
        self.assertIsNone(r_no_eff.json["stages"]["build"]["effort"])
        self.assertEqual(r_no_eff.json["stages"]["build"]["hard"]["driver"], "antigravity")
        saved_p = origin_profile(w)
        self.assertNotIn("effort", saved_p["ai_tool"]["stages"]["build"])
        self.assertEqual(saved_p["ai_tool"]["stages"]["build"]["hard"]["model"], "gemini-4-neon")

        # Second machine catches up after one watch pass.
        self.assertIsNone(b.run("stages").json["stages"]["build"])
        b.at(T0)
        b_st = b.run("stages").json
        self.assertEqual(b_st["stages"]["build"]["driver"], "codex")
        self.assertIsNone(b_st["stages"]["build"]["effort"])
        self.assertEqual(b_st["stages"]["build"]["hard"]["driver"], "antigravity")

        # Clear build-hard puts hard tasks back on the build stage.
        r_clr = a.run("stages", "clear", "build-hard")
        self.assertEqual((r_clr.status, r_clr.json["saved"], r_clr.json["changed"]), (0, True, True), r_clr)
        self.assertEqual(origin_log(w), "Zuuba|zuuba: staged mode, hard building back on the build stage (the user's order)")
        self.assertIsNone(r_clr.json["stages"]["build"]["hard"])
        self.assertEqual(r_clr.json["stages"]["build"]["covers"], ["build", "build_small", "build_hard"])
        self.assertNotIn("hard", origin_profile(w)["ai_tool"]["stages"]["build"])

        # Set plan and review, then switch on: saves on: true and gives `next` hint for multi-machine project.
        self.assertEqual(a.run("stages", "set", "plan", "--driver", "codex", "--model", "gpt-6.2-astra", "--effort", "high").status, 0)
        self.assertEqual(a.run("stages", "set", "review", "--driver", "claude-code", "--model", "opus", "--effort", "xhigh").status, 0)
        r_on = a.run("stages", "on")
        self.assertEqual((r_on.status, r_on.json["ok"], r_on.json["saved"], r_on.json["changed"], r_on.json["on"]),
                         (0, True, True, True, True), r_on)
        self.assertEqual(origin_log(w), "Zuuba|zuuba: staged mode on (the user's order)")
        self.assertEqual(r_on.json.get("next"),
                         "every other machine needs each stage's tool ready to run workers: run zuuba up there")

        # Off saves on: false and keeps every stage.
        r_off = a.run("stages", "off")
        self.assertEqual((r_off.status, r_off.json["ok"], r_off.json["saved"], r_off.json["changed"], r_off.json["on"]),
                         (0, True, True, True, False), r_off)
        self.assertEqual(origin_log(w), "Zuuba|zuuba: staged mode off (the user's order)")
        self.assertEqual(r_off.json["stages"]["plan"]["driver"], "codex")
        self.assertEqual(r_off.json["stages"]["build"]["driver"], "codex")
        self.assertEqual(r_off.json["stages"]["review"]["driver"], "claude-code")

        # Single-machine profile omits `next` on `stages on`.
        one_machine = [m for m in k.profile()["machines"]["list"] if m["name"] == "maca"]
        w1 = World(self, **{"machines.list": one_machine, "ai_tool.stages": dict(STAGES_BASE, on=False)})
        m1 = with_all_tools(stand_ins(w1.machine("maca")))
        on1 = m1.run("stages", "on")
        self.assertEqual((on1.status, on1.json["on"], on1.json["saved"]), (0, True, True), on1)
        self.assertNotIn("next", on1.json)

    def test_refusals_exit_3_with_nothing_saved_on_origin(self):
        w = World(self)
        a = with_all_tools(stand_ins(w.machine("maca")))
        tip = origin_tip(w)

        def assert_refused(argv, pattern):
            r = a.run(*argv)
            self.assertEqual((r.status, r.json["ok"], r.json["saved"]), (3, True, False), (argv, r))
            self.assertTrue(r.json["refused"], (argv, r))
            self.assertRegex(" ".join(r.json["refused"]), pattern, (argv, r))
            self.assertEqual(origin_tip(w), tip, argv)
            return r

        # Unlisted model.
        assert_refused(
            ["stages", "set", "build", "--driver", "codex", "--model", "no-such-model", "--effort", "high"],
            r"build: codex does not list the model no-such-model \(it takes: ",
        )
        # Effort not in EFFORTS (`max`).
        assert_refused(
            ["stages", "set", "review", "--driver", "claude-code", "--model", "opus", "--effort", "max"],
            r"review: opus on claude-code takes the efforts low, medium, high, xhigh, not max",
        )
        # Effort the model does not take (antigravity gemini-4-carbon stops at high).
        assert_refused(
            ["stages", "set", "build", "--driver", "antigravity", "--model", "gemini-4-carbon", "--effort", "xhigh"],
            r"build: gemini-4-carbon on antigravity takes the efforts low, medium, high, not xhigh",
        )
        # Codex local catalog: effort not listed in catalog (and `max` even if in catalog) refused; catalog-only model accepted.
        write_codex_catalog(a, [
            {"slug": "gpt-6.2-sol", "visibility": "list", "default_reasoning_level": "low",
             "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}, {"effort": "max"}]},
            {"slug": "gpt-6.3-preview", "visibility": "list", "default_reasoning_level": "high",
             "supported_reasoning_levels": [{"effort": "medium"}, {"effort": "high"}]},
            {"slug": "gpt-6.3-maxonly", "visibility": "list", "default_reasoning_level": "max",
             "supported_reasoning_levels": [{"effort": "max"}]},
        ])
        assert_refused(
            ["stages", "set", "build", "--driver", "codex", "--model", "gpt-6.2-sol", "--effort", "xhigh"],
            r"build: gpt-6\.2-sol on codex takes the efforts low, high, not xhigh",
        )
        assert_refused(
            ["stages", "set", "build", "--driver", "codex", "--model", "gpt-6.2-sol", "--effort", "max"],
            r"build: gpt-6\.2-sol on codex takes the efforts low, high, not max",
        )
        assert_refused(
            ["stages", "set", "build", "--driver", "codex", "--model", "gpt-6.3-maxonly", "--effort", "high"],
            r"build: gpt-6\.3-maxonly on codex takes no effort Zuuba offers \(leave --effort out\), not high",
        )
        # build-hard before build is set.
        assert_refused(
            ["stages", "set", "build-hard", "--driver", "codex", "--model", "gpt-6.2-sol", "--effort", "high"],
            r"set the build stage first",
        )
        # `on` with stages unset.
        r_unset = assert_refused(["stages", "on"], r"plan is not set.*build is not set.*review is not set")
        self.assertEqual(r_unset.json["refused"], ["plan is not set", "build is not set", "review is not set"])

        # Catalog-only Codex model is accepted!
        ok_cat = a.run("stages", "set", "plan", "--driver", "codex", "--model", "gpt-6.3-preview", "--effort", "high")
        self.assertEqual((ok_cat.status, ok_cat.json["saved"], ok_cat.json["changed"]), (0, True, True), ok_cat)

        # `on` with a stage whose model/effort is refused (pushed onto main directly as a broken stage).
        w.push_profile(**{"ai_tool.stages": {
            "on": False,
            "plan": {"driver": "codex", "model": "gpt-6.2-astra", "effort": "high"},
            "build": {"driver": "antigravity", "model": "gemini-4-carbon", "effort": "xhigh"},
            "review": {"driver": "claude-code", "model": "opus", "effort": "xhigh"},
        }})
        a.at(T0)
        tip = origin_tip(w)
        assert_refused(["stages", "on"], r"build: gemini-4-carbon on antigravity takes the efforts low, medium, high, not xhigh")

        # `on` with antigravity not ready (its stand-in removed: ensure_worker_ready(check=True) answers `would`).
        w.push_profile(**{"ai_tool.stages": dict(STAGES_BASE, on=False)})
        a.at(T0)
        os.unlink(os.path.join(a.bin, "agy"))
        tip = origin_tip(w)
        assert_refused(["stages", "on"], r"build: antigravity is not ready to run workers on this machine:")

        # `on` also refuses when only build.hard names an unready tool.
        w.push_profile(**{"ai_tool.stages": {
            "on": False,
            "plan": {"driver": "codex", "model": "gpt-6.2-astra", "effort": "high"},
            "build": {
                "driver": "codex",
                "model": "gpt-6.2-sol",
                "effort": "high",
                "hard": {"driver": "antigravity", "model": "gemini-4-neon", "effort": "high"},
            },
            "review": {"driver": "claude-code", "model": "opus", "effort": "xhigh"},
        }})
        a.at(T0)
        tip = origin_tip(w)
        assert_refused(["stages", "on"], r"build\.hard: antigravity is not ready to run workers on this machine:")

        # `set` of a tool not ready while staged mode is on is refused with nothing saved.
        w.push_profile(**{"ai_tool.stages": {
            "on": True,
            "plan": {"driver": "codex", "model": "gpt-6.2-astra", "effort": "high"},
            "build": {"driver": "codex", "model": "gpt-6.2-sol", "effort": "high"},
            "review": {"driver": "claude-code", "model": "opus", "effort": "xhigh"},
        }})
        a.at(T0)
        tip = origin_tip(w)
        assert_refused(
            ["stages", "set", "build", "--driver", "antigravity", "--model", "gemini-4-neon", "--effort", "medium"],
            r"build: antigravity is not ready to run workers on this machine:",
        )

    def test_bad_usage_exits_2_and_protected_main_save_refusal_exits_0(self):
        w = World(self)
        a = with_all_tools(stand_ins(w.machine("maca")))
        tip = origin_tip(w)

        bad_cases = (
            ("stages", "set", "build", "--driver", "abacus", "--model", "x"),
            ("stages", "set", "--driver", "codex", "--model", "gpt-6.2-sol"),
            ("stages", "set", "build", "--driver", "codex"),
            ("stages", "set", "build", "--model", "gpt-6.2-sol"),
            ("stages", "set", "build", "--driver", "codex", "--model", "gpt-6.2-sol", "--effort", ""),
            ("stages", "clear", "plan"),
            ("stages", "clear"),
            ("stages", "on", "build"),
            ("stages", "off", "build"),
            ("stages", "status", "build"),
            ("stages", "status", "--driver", "codex"),
        )
        for argv in bad_cases:
            r = a.run(*argv)
            self.assertEqual(r.status, 2, (argv, r))
        self.assertEqual(origin_tip(w), tip)

        # A main branch that refuses direct pushes: exit 0, ok False, saved False, nothing changed.
        hook = os.path.join(w.origin, "hooks", "pre-receive")
        k.write_stub(hook, "#!/bin/sh\nwhile read old new ref; do [ \"$ref\" = refs/heads/main ] && "
                           "{ echo 'protected branch' >&2; exit 1; }; done\nexit 0\n")
        refused = a.run("stages", "set", "build", "--driver", "codex", "--model", "gpt-6.2-sol", "--effort", "high")
        self.assertEqual((refused.status, refused.json["ok"], refused.json["saved"]), (0, False, False), refused)
        self.assertRegex(refused.json["error"], "did not take the change.*pull request")
        self.assertEqual(origin_tip(w), tip)

        # Origin out of reach gives exit 1.
        no_origin = staged_box(self)
        offline = no_origin.run("stages", "set", "build", "--driver", "codex", "--model", "gpt-6.2-sol", "--effort", "high")
        self.assertEqual((offline.status, offline.json["ok"]), (1, False), offline)
        self.assertRegex(offline.json["error"], "cannot reach origin")

        # Direct test of profilestore.DELETE on absent and non-dict intermediate paths: creates nothing and changes nothing.
        w_del = World(self)
        m_del = w_del.machine("maca")
        self.assertTrue(profilestore.save(m_del.repo, "main", {}, "zuuba: canonical")["ok"])
        tip_del = origin_tip(w_del)
        res = profilestore.save(
            m_del.repo, "main",
            {"ai_tool.stages.build.hard": profilestore.DELETE, "ai_tool.driver.sub": profilestore.DELETE},
            "zuuba: no-op",
        )
        self.assertEqual((res["ok"], res["changed"]), (True, False), res)
        self.assertEqual(origin_tip(w_del), tip_del)
        self.assertNotIn("stages", origin_profile(w_del)["ai_tool"])

    def test_saving_actions_fetch_main_first_so_a_stale_machine_never_reverses_another(self):
        # 1. maca sets all three stages and switches staged mode on; stale macb (no watch pass yet) runs `set`,
        # `clear build-hard`, and `off` without reversing `on` or silently no-oping against stale local state.
        w = World(self)
        a = with_all_tools(stand_ins(w.machine("maca")))
        b = with_all_tools(stand_ins(w.machine("macb")))

        self.assertEqual(a.run("stages", "set", "plan", "--driver", "codex", "--model", "gpt-6.2-astra", "--effort", "high").status, 0)
        self.assertEqual(a.run("stages", "set", "build", "--driver", "codex", "--model", "gpt-6.2-sol", "--effort", "high").status, 0)
        self.assertEqual(a.run("stages", "set", "review", "--driver", "claude-code", "--model", "opus", "--effort", "xhigh").status, 0)
        self.assertEqual(a.run("stages", "on").status, 0)
        self.assertTrue(origin_profile(w)["ai_tool"]["stages"]["on"])
        # macb's read-only view is still stale (no stages block).
        self.assertFalse(b.run("stages").json["on"])
        self.assertIsNone(b.run("stages").json["stages"]["build"])

        # Stale macb sets build: must NOT overwrite `on: true` with `on: false`.
        r_set = b.run("stages", "set", "build", "--driver", "codex", "--model", "gpt-6.2-sol")
        self.assertEqual((r_set.status, r_set.json["saved"], r_set.json["changed"], r_set.json["on"]),
                         (0, True, True, True), r_set)
        self.assertTrue(origin_profile(w)["ai_tool"]["stages"]["on"])

        # maca adds build-hard; stale macb clears it without a prior watch pass.
        self.assertEqual(a.run("stages", "set", "build-hard", "--driver", "antigravity", "--model", "gemini-4-neon", "--effort", "high").status, 0)
        self.assertIn("hard", origin_profile(w)["ai_tool"]["stages"]["build"])
        r_clr = b.run("stages", "clear", "build-hard")
        self.assertEqual((r_clr.status, r_clr.json["saved"], r_clr.json["changed"]), (0, True, True), r_clr)
        self.assertNotIn("hard", origin_profile(w)["ai_tool"]["stages"]["build"])

        # 2. Stale macb running `stages off` against an `on: true` origin must actually turn it off.
        w2 = World(self)
        b2 = with_all_tools(stand_ins(w2.machine("macb")))
        w2.push_profile(**{"ai_tool.stages": STAGES_BASE})
        r_off = b2.run("stages", "off")
        self.assertEqual((r_off.status, r_off.json["saved"], r_off.json["changed"], r_off.json["on"]),
                         (0, True, True, False), r_off)
        self.assertFalse(origin_profile(w2)["ai_tool"]["stages"]["on"])

        # 3. Stale macb without antigravity running `set build --driver antigravity` while origin is `on: true`
        # must fetch `on: true` first and refuse (exit 3) instead of saving an unready tool while on.
        w3 = World(self)
        b3 = with_all_tools(stand_ins(w3.machine("macb")))
        os.unlink(os.path.join(b3.bin, "agy"))
        w3.push_profile(**{"ai_tool.stages": {
            "on": True,
            "plan": {"driver": "codex", "model": "gpt-6.2-astra", "effort": "high"},
            "build": {"driver": "codex", "model": "gpt-6.2-sol", "effort": "high"},
            "review": {"driver": "claude-code", "model": "opus", "effort": "xhigh"},
        }})
        tip3 = origin_tip(w3)
        r_unready = b3.run("stages", "set", "build", "--driver", "antigravity", "--model", "gemini-4-neon", "--effort", "medium")
        self.assertEqual((r_unready.status, r_unready.json["saved"]), (3, False), r_unready)
        self.assertRegex(" ".join(r_unready.json["refused"]), r"build: antigravity is not ready")
        self.assertEqual(origin_tip(w3), tip3)

        # 4. Stale macb running `stages on` must check the latest origin stages, not its stale local copy.
        w4 = World(self, **{"ai_tool.stages": dict(STAGES_BASE, on=False)})
        b4 = with_all_tools(stand_ins(w4.machine("macb")))
        # Locally b4 sees valid stages (off), while origin now has a broken build effort.
        w4.push_profile(**{"ai_tool.stages": {
            "on": False,
            "plan": {"driver": "codex", "model": "gpt-6.2-astra", "effort": "high"},
            "build": {"driver": "antigravity", "model": "gemini-4-carbon", "effort": "xhigh"},
            "review": {"driver": "claude-code", "model": "opus", "effort": "xhigh"},
        }})
        tip4 = origin_tip(w4)
        r_on = b4.run("stages", "on")
        self.assertEqual((r_on.status, r_on.json["saved"]), (3, False), r_on)
        self.assertRegex(" ".join(r_on.json["refused"]), r"build: gemini-4-carbon on antigravity takes")
        self.assertEqual(origin_tip(w4), tip4)


class EndToEnd(unittest.TestCase):
    def test_one_order_through_all_three_stages_to_landable_pr(self):
        w = World(self, **{"ai_tool.stages": STAGES_WITH_HARD})
        a = with_all_tools(stand_ins(w.machine("maca")))

        # Staged mode is on and ready on this machine.
        st = a.run("stages")
        self.assertEqual((st.status, st.json["ok"], st.json["on"], st.json["can_switch_on"]), (0, True, True, True), st)
        self.assertEqual(st.json["why_not"], [])

        brief = a.brief()

        def finish_claude_worker(name, uid, text):
            rows_now = a.sessions()
            target = next(r for r in rows_now if r["name"] == name)
            target["status"] = "idle"
            a.set_sessions(rows_now)
            a.transcript(target["sessionId"], [said(uid, text)])

        # Stage 1: plan on codex (gpt-6.2-astra high).
        p1 = a.run("spawn", "demo-w-7-plan", "--brief", brief, "--job", "plan")
        self.assertEqual((p1.status, p1.json["driver"], p1.json["model"], p1.json["effort"]),
                         (0, "codex", "gpt-6.2-astra", "high"), p1)
        wait_for_finished(self, a, "demo-w-7-plan")
        pend1 = a.run("pending").json["waiting"]
        self.assertEqual([(x["name"], x["driver"], x["ask"]["kind"]) for x in pend1],
                         [("demo-w-7-plan", "codex", "finished")])
        self.assertIn("Codex verdict: MERGE", pend1[0]["ask"]["text"])
        self.assertEqual(a.run("pending").json["waiting"], [])
        self.assertTrue(a.run("stop", "demo-w-7-plan").json["stopped"])

        # Stage 2: build --size hard on antigravity (gemini-4-neon high).
        b1 = a.run("spawn", "demo-w-7-build", "--brief", brief, "--size", "hard")
        self.assertEqual((b1.status, b1.json["driver"], b1.json["model"], b1.json["effort"]),
                         (0, "antigravity", "gemini-4-neon", "high"), b1)
        wait_for_finished(self, a, "demo-w-7-build")
        pend2 = a.run("pending").json["waiting"]
        self.assertEqual([(x["name"], x["driver"], x["ask"]["kind"]) for x in pend2],
                         [("demo-w-7-build", "antigravity", "finished")])
        self.assertIn("Antigravity triage: all clear", pend2[0]["ask"]["text"])
        self.assertEqual(a.run("pending").json["waiting"], [])
        self.assertTrue(a.run("stop", "demo-w-7-build").json["stopped"])

        # Stage 3: review-1, fix-1, review-2 all on claude-code (opus xhigh).
        for worker, job_kind, uid, msg in (
            ("demo-w-7-review-1", "review", "u-rev1", "FIX REQUIRED: handle empty input"),
            ("demo-w-7-fix-1",    "fix",    "u-fix1", "FIXED #7 " + HEAD),
            ("demo-w-7-review-2", "review", "u-rev2", "MERGE: clean"),
        ):
            sp = a.run("spawn", worker, "--brief", brief, "--job", job_kind)
            self.assertEqual((sp.status, sp.json["driver"], sp.json["model"], sp.json["effort"]),
                             (0, "claude-code", "opus", "xhigh"), (worker, sp))
            finish_claude_worker(worker, uid, msg)
            pend = a.run("pending").json["waiting"]
            self.assertEqual([(x["name"], x["driver"], x["ask"]["kind"], x["ask"]["text"]) for x in pend],
                             [(worker, "claude-code", "finished", msg)], worker)
            self.assertEqual(a.run("pending").json["waiting"], [], worker)
            self.assertTrue(a.run("stop", worker).json["stopped"], worker)

        # Stand-in change #7: unreviewed is not landable; after recording review-2's verdict, check-pr says landable.
        change(a, 7, BIG)
        before_pr = a.run("check-pr", "7", HEAD)
        self.assertEqual((before_pr.status, before_pr.json["landable"]), (0, False), before_pr)
        rec = a.run("review", "record", "7", "--head", HEAD, "--by", "demo-w-7-review-2")
        self.assertEqual((rec.status, rec.json["ok"], rec.json["recorded"]), (0, True, True), rec)
        after_pr = a.run("check-pr", "7", HEAD)
        self.assertEqual((after_pr.status, after_pr.json["landable"]), (0, True), after_pr)


if __name__ == "__main__":
    unittest.main()
