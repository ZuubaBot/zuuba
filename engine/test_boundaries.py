"""The lines the engine must not cross.

The engine holds no project's name or settings and reaches the AI tool, the
chat channel and the machine only through a driver. A driver stands alone.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import ast
import glob
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import context  # noqa: E402
import testkit as k  # noqa: E402

ENGINE = sorted(p for p in glob.glob(os.path.join(k.ENGINE, "*.py"))
                if not os.path.basename(p).startswith(("test_", "testkit")))
DRIVERS = sorted(glob.glob(os.path.join(k.ROOT, "drivers", "*", "driver.py")))

# Words that belong to one AI tool, one chat channel or one kind of machine.
THEIRS = re.compile(r"claude|anthropic|opus|sonnet|haiku|\bfable\b|codex|openai|gpt-|antigravity|\bagy\b|gemini|"
                    r"telegram|bot api|launchd|launchctl|plist|caffeinate|memory_pressure|macos|\bmacs?\b", re.I)
# The code host is not behind a driver, but only these modules may speak to it:
# the merge batch, and the one module the guards ask it through.
CODE_HOST = re.compile(r"\bgh\b|github", re.I)
MAY_USE_CODE_HOST = ("merge.py", "codehost.py")


def imports(path):
    with open(path) as fh:
        tree = ast.parse(fh.read())
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


class Boundaries(unittest.TestCase):
    def test_the_engine_names_no_ai_tool_chat_channel_or_machine_type(self):
        self.assertGreater(len(ENGINE), 8)
        for path in ENGINE:
            with open(path) as fh:
                for n, line in enumerate(fh, 1):
                    self.assertIsNone(THEIRS.search(line), "%s:%d names what only a driver may know: %s"
                                      % (os.path.basename(path), n, line.strip()))

    def test_only_the_merge_module_and_the_guards_door_speak_to_the_code_host(self):
        for path in ENGINE:
            if os.path.basename(path) in MAY_USE_CODE_HOST:
                continue
            with open(path) as fh:
                for n, line in enumerate(fh, 1):
                    self.assertIsNone(CODE_HOST.search(line), "%s:%d: %s" % (os.path.basename(path), n, line.strip()))

    def test_the_engine_reads_no_setting_from_the_environment_that_a_profile_holds(self):
        # What is left is where things are on this machine, and hooks for tests.
        # ZUUBA_CHECK_SLOT is not a setting: a run of the checks sets it for
        # what it starts, so nothing queues twice.
        allowed = {"ZUUBA_HOME", "ZUUBA_CHECKOUT", "ZUUBA_PROJECT", "ZUUBA_CHECK_SLOT_DIR", "ZUUBA_SID_TRIES",
                   "ZUUBA_STOP_WAIT_S", "ZUUBA_LOCK_WAIT_S", "ZUUBA_ORDER_WAIT_S", "ZUUBA_START_FAILURES",
                   "ZUUBA_TEST_NOW",
                   "ZUUBA_TEST_DAY_START", "PATH", "ZUUBA_CHECK_SLOT", "ZUUBA_CHECK_WAIT_S",
                   # `up`: leave every checkout as it is (a test never pulls one), and how long
                   # to wait for the background job runner.
                   "ZUUBA_NO_UPDATE", "ZUUBA_JOB_WAIT_S"}
        for path in ENGINE:
            with open(path) as fh:
                text = fh.read()
            names = set(re.findall(r"environ(?:\.get|\.setdefault)?[\[(]\s*\"([A-Z_]+)\"", text))
            names |= set(re.findall(r"env_int\(\"([A-Z_]+)\"", text))
            self.assertLessEqual(names, allowed, os.path.basename(path))

    def test_a_driver_uses_the_standard_library_and_nothing_of_the_engines(self):
        mine = {os.path.basename(p)[:-3] for p in glob.glob(os.path.join(k.ENGINE, "*.py"))} | {"check"}
        self.assertEqual(len(DRIVERS), 6)
        for path in DRIVERS:
            used = imports(path)
            self.assertFalse(used & mine, "%s imports the engine: %s" % (path, used & mine))
            stdlib = getattr(sys, "stdlib_module_names", None)   # Python 3.10 and later
            if stdlib:
                self.assertLessEqual(used, set(stdlib), path)

    def test_every_shipped_driver_provides_what_its_kind_must_and_the_readme_explains_each(self):
        with open(os.path.join(k.ROOT, "drivers", "README.md")) as fh:
            readme = fh.read()
        for name, kind in (("claude-code", "ai_tool"), ("codex", "ai_tool"), ("antigravity", "ai_tool"),
                           ("telegram", "chat_channel"), ("macos", "machine"), ("linux", "machine")):
            context.load_driver(name, kind)   # raises if a function is missing
            for function in context.INTERFACE[kind]:
                self.assertIn("`%s(" % function, readme, "drivers/README.md does not explain %s" % function)

    def test_the_jobs_an_ai_tool_driver_proposes_are_a_valid_answer(self):
        schema = context.profile_check.load_json(context.profile_check.PROFILE_SCHEMA)
        jobs = schema["properties"]["ai_tool"]["properties"]["jobs"]["properties"]
        deprecated = {name for name, sub in jobs.items() if sub.get("deprecated")}
        for tool in ("claude-code", "codex", "antigravity"):
            driver = context.load_driver(tool, "ai_tool")
            p = k.profile(**{"ai_tool.driver": tool, "ai_tool.jobs": driver.DEFAULT_JOBS})
            self.assertEqual(context.profile_check.check_profile(p), [], tool)
            needed = {"manager", "build", "procedure", "log_reading"}
            self.assertLessEqual(needed, set(driver.DEFAULT_JOBS), tool)
            self.assertLessEqual(set(driver.DEFAULT_JOBS), needed | set(context.JOB_FALLBACK), tool)
            # A job kept only so old profiles stay valid is never proposed for a new one.
            self.assertIn("relay", deprecated)
            self.assertFalse(deprecated & set(driver.DEFAULT_JOBS), tool)
            # One model builds, whatever the size, until a project says otherwise: that is what was proven.
            # A hard task may get more effort on it; a cheaper model for small tasks is the user's choice.
            self.assertNotIn("build_small", driver.DEFAULT_JOBS, tool)
            hard = driver.DEFAULT_JOBS.get("build_hard")
            if hard:
                self.assertEqual(hard["model"], driver.DEFAULT_JOBS["build"]["model"], tool)
                self.assertNotEqual(hard, driver.DEFAULT_JOBS["build"], tool)
            # The proposal uses only the names the driver says its tool takes.
            for kind, job in driver.DEFAULT_JOBS.items():
                self.assertIn(job["model"], driver.MODELS, "%s:%s" % (tool, kind))
                self.assertIn(job.get("advisor") or job["model"], driver.MODELS, "%s:%s" % (tool, kind))
                if job.get("effort"):
                    self.assertIn(job["effort"], driver.EFFORTS, "%s:%s" % (tool, kind))
            # Every AI tool driver declares official documentation sources for `zuuba tools`.
            sources = getattr(driver, "SOURCES", None)
            self.assertIsInstance(sources, dict, tool)
            self.assertGreaterEqual(len(sources), 2, tool)
            for label, url in sources.items():
                self.assertTrue(str(url).startswith("https://"), "%s:%s" % (tool, label))

    def test_the_kinds_of_job_the_engine_knows_are_the_ones_the_profile_format_has(self):
        with open(os.path.join(k.ROOT, "profile", "schema.json")) as fh:
            schema = json.load(fh)
        ai = schema["properties"]["ai_tool"]["properties"]
        self.assertEqual(set(context.JOBS), set(ai["jobs"]["properties"]))
        self.assertLessEqual(set(context.JOB_FALLBACK), set(context.JOBS))
        self.assertLessEqual(set(context.STAGE_OF), set(context.JOBS))
        self.assertEqual(set(context.STAGE_OF.values()), set(ai["stages"]["properties"]) - {"on"})

    def test_a_driver_missing_a_function_is_refused_by_name(self):
        with self.assertRaisesRegex(RuntimeError, "telegram driver does not provide: sessions, start"):
            context.load_driver("telegram", "ai_tool")
        with self.assertRaisesRegex(RuntimeError, "no driver for carrier-pigeon"):
            context.load_driver("carrier-pigeon", "chat_channel")

    def test_every_driver_the_profile_format_offers_exists(self):
        with open(os.path.join(k.ROOT, "profile", "schema.json")) as fh:
            schema = json.load(fh)
        props = schema["properties"]
        offered = (props["ai_tool"]["properties"]["driver"]["enum"]
                   + props["reach"]["properties"]["channel"]["enum"]
                   + props["machines"]["properties"]["list"]["items"]["properties"]["type"]["enum"])
        self.assertEqual(sorted(offered), sorted(os.path.basename(os.path.dirname(p)) for p in DRIVERS))


if __name__ == "__main__":
    unittest.main()
