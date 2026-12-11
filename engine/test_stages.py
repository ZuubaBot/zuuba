"""Staged mode: job resolution, off-is-unchanged proof, tools in use, and failover.

Every test runs on a sealed temporary machine with stand-in tools, never
reaching the real home folder or real AI tool binaries.

  python3 -m unittest discover -s engine -p 'test_stages.py'
"""

import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_drivers_multi import with_all_tools  # noqa: E402
from test_up import machine, rows, stand_ins  # noqa: E402
from testkit import T0, World, sandbox  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
