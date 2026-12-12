"""The flow runner's tool and its pages, against stand-ins.

Nothing here reaches a simulator, an emulator, a phone or Maestro. `maestro`,
`xcrun` and `adb` are small programs in a folder that is first on PATH, and
everything they know is one file, world.json.

  python3 -m unittest discover -s packs/device-testing -p 'test_*.py'
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

PACK = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(PACK))
TOOL = os.path.join(PACK, "run-maestro", "run_flows.py")
sys.path[:0] = [os.path.join(ROOT, "engine")]
import testkit_prose as prose  # noqa: E402

SIM = "11111111-2222-3333-4444-555555555555"

FAKE_MAESTRO = r'''#!/usr/bin/env python3
import json, os, re, sys, time
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
W = os.path.join(d, "world.json"); world = json.load(open(W))
with open(os.path.join(d, "maestro.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
def flag(n): return args[args.index(n) + 1] if n in args else None
device = flag("--device")
i = args.index("test") + 1
files = []
while i < len(args):
    if args[i] in ("--format", "--output", "--test-output-dir", "--debug-output", "-e"): i += 2; continue
    files.append(args[i]); i += 1
time.sleep(world.get("sleep", 0))
print("running with -e values that must stay in the log file only")
if world.get("no_report"): sys.exit(1)
def name(f):
    for line in open(f):
        if line.strip() == "---": break
        m = re.match(r"^name:\s*(.+?)\s*$", line)
        if m: return m.group(1)
    return os.path.splitext(os.path.basename(f))[0]
cases, bad = [], 0
for f in files:
    n = name(f)
    fails = world["fails"].get(n, 0)
    if fails:
        world["fails"][n] = fails - 1; bad += 1
        shots = os.path.join(flag("--test-output-dir"), n, "screenshots")
        os.makedirs(shots, exist_ok=True); open(os.path.join(shots, "failing-step.png"), "w").write("png")
        cases.append('<testcase id="%s" name="%s" classname="%s" time="3.5" status="ERROR"><failure message="Element not found: Sign in"/></testcase>' % (n, n, n))
    else:
        cases.append('<testcase id="%s" name="%s" classname="%s" time="2.0" status="SUCCESS"/>' % (n, n, n))
json.dump(world, open(W, "w"))
if not world.get("empty_report"):
    open(flag("--output"), "w").write('<?xml version="1.0"?><testsuites><testsuite name="Test Suite" tests="%d" failures="%d">%s</testsuite></testsuites>'
                                     % (len(cases), bad, "".join(cases)))
else:
    open(flag("--output"), "w").write('<?xml version="1.0"?><testsuites><testsuite name="Test Suite" tests="0"/></testsuites>')
sys.exit(1 if bad or world.get("exit_anyway") else 0)
'''

FAKE_XCRUN = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["STUB_DIR"]; world = json.load(open(os.path.join(d, "world.json")))
args = sys.argv[1:]
if args[:2] == ["simctl", "list"]:
    print(json.dumps({"devices": {"com.apple.CoreSimulator.SimRuntime.iOS-27-0": [
        {"udid": u, "name": "iPhone", "state": "Booted"} for u in world["sims"]]}})); sys.exit(0)
if args[:2] == ["simctl", "listapps"]:
    print("\n".join('"%s" = {};' % a for a in world["apps"])); sys.exit(0)
sys.exit(252)
'''

FAKE_ADB = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["STUB_DIR"]; world = json.load(open(os.path.join(d, "world.json")))
args = sys.argv[1:]
if args == ["devices"]:
    print("List of devices attached"); [print("%s\tdevice" % s) for s in world["attached"]]; sys.exit(0)
rest = args[2:]
if rest[:3] == ["shell", "getprop", "sys.boot_completed"]: print("1" if args[1] not in world.get("starting", []) else ""); sys.exit(0)
if rest[:4] == ["shell", "pm", "list", "packages"]: print("\n".join("package:" + a for a in world["apps"])); sys.exit(0)
sys.exit(252)
'''


class World:
    def __init__(self, case, **world):
        tmp = tempfile.TemporaryDirectory(prefix="device-test-")
        case.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.bin = os.path.join(self.dir, "bin")
        os.makedirs(self.bin)
        for name, text in (("maestro", FAKE_MAESTRO), ("xcrun", FAKE_XCRUN), ("adb", FAKE_ADB)):
            with open(os.path.join(self.bin, name), "w") as fh:
                fh.write(text.replace("#!/usr/bin/env python3", "#!" + sys.executable, 1))
            os.chmod(os.path.join(self.bin, name), 0o755)
        self.world = dict({"sims": [SIM], "attached": ["emulator-5554"], "apps": ["example.demo.app"], "fails": {}}, **world)
        self.save()
        self.flows = os.path.join(self.dir, "flows")
        os.makedirs(self.flows)
        for n in ("sign-in", "book-a-class", "cancel-a-booking"):
            with open(os.path.join(self.flows, n + ".yaml"), "w") as fh:
                fh.write("appId: example.demo.app\nname: %s\n---\n- launchApp\n" % n)
        self.env = dict({k: v for k, v in os.environ.items() if not k.startswith(("STUB_", "ZUUBA_"))},
                        PATH="%s:/usr/bin:/bin" % self.bin, STUB_DIR=self.dir, ZUUBA_DEVICE_LOCK_DIR=os.path.join(self.dir, "locks"))

    def save(self):
        with open(os.path.join(self.dir, "world.json"), "w") as fh:
            json.dump(self.world, fh)

    def load(self):
        with open(os.path.join(self.dir, "world.json")) as fh:
            self.world = json.load(fh)
        return self.world

    def tool(self, *args):
        p = subprocess.run([sys.executable, TOOL] + list(args), env=self.env, capture_output=True, text=True)
        p.lines = p.stdout.strip().splitlines()
        p.last = (p.lines or [""])[-1]
        return p

    def run(self, *more, device=SIM, out="out"):
        return self.tool("run", "--device", device, "--app-id", "example.demo.app", "--out", os.path.join(self.dir, out),
                         *(more or (self.flows,)))

    def runner_calls(self):
        try:
            with open(os.path.join(self.dir, "maestro.log")) as fh:
                return [json.loads(line) for line in fh if line.strip()]
        except OSError:
            return []

    def summary(self, out="out"):
        with open(os.path.join(self.dir, out, "summary.json")) as fh:
            return json.load(fh)


class Results(unittest.TestCase):
    def test_every_flow_passing_the_first_time_is_a_pass_and_it_runs_on_the_named_device(self):
        w = World(self)
        p = w.run()
        self.assertEqual((p.returncode, p.last), (0, "DEVICE RUN PASSED: 3 of 3 flows on %s" % SIM), p.stderr)
        call = w.runner_calls()[0]
        self.assertEqual(call[:3], ["--device", SIM, "test"])       # never "whichever is booted"
        self.assertIn("junit", call)
        s = w.summary()
        self.assertEqual({r["result"] for r in s["flows"]}, {"passed"})
        self.assertTrue(os.path.isfile(os.path.join(w.dir, "out", "summary.md")))

    def test_a_flow_that_fails_and_fails_again_alone_fails_the_run_with_its_screenshot(self):
        w = World(self, fails={"book-a-class": 2})
        p = w.run()
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertTrue(p.last.startswith("DEVICE RUN FAILED: 1 of 3 flows failed on"), p.last)
        row = next(r for r in w.summary()["flows"] if r["name"] == "book-a-class")
        self.assertEqual((row["result"], row["again"]), ("failed", "failed again when run alone"))
        self.assertIn("Element not found", row["why"])
        self.assertTrue(row["screenshots"] and row["screenshots"][0].endswith("failing-step.png"), row)
        again = w.runner_calls()[1]
        self.assertEqual([a for a in again if a.endswith(".yaml")], [os.path.join(w.flows, "book-a-class.yaml")])   # alone

    def test_a_flow_that_passes_only_when_run_again_alone_is_flaky_and_flaky_is_not_a_pass(self):
        w = World(self, fails={"sign-in": 1})
        p = w.run()
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertTrue(p.last.startswith("DEVICE RUN FLAKY: 1 of 3 flows passed only when run again alone"), p.last)
        self.assertIn("flaky is not a pass", p.last)
        self.assertEqual(len(w.runner_calls()), 2)                    # run again once, never a third time
        w = World(self, fails={"sign-in": 5})
        w.run()
        self.assertEqual(len(w.runner_calls()), 2)

    def test_an_empty_or_missing_report_is_not_a_pass(self):
        for world, words in (({"no_report": True}, "wrote no readable report"), ({"empty_report": True}, "names no flow"),
                             ({"exit_anyway": True}, "names no failing flow")):
            w = World(self, **world)
            p = w.run()
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertIn(words, p.last)
            self.assertTrue(p.last.startswith("DEVICE RUN COULD NOT RUN"))

    def test_a_ready_flow_that_fails_stops_the_run_and_says_nothing_about_the_change(self):
        w = World(self, fails={"sign-in": 1})
        p = w.run("--ready-flow", os.path.join(w.flows, "sign-in.yaml"), os.path.join(w.flows, "book-a-class.yaml"))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("the app was not ready to test", p.last)
        self.assertEqual(len(w.runner_calls()), 1)                    # nothing else was run

    def test_values_given_to_the_flows_are_never_printed_or_written_down(self):
        w = World(self)
        p = w.run("--env", "TEST_PASSWORD=never-shown-anywhere", w.flows)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("TEST_PASSWORD=never-shown-anywhere", w.runner_calls()[0])   # handed to the runner
        for root, _, names in os.walk(os.path.join(w.dir, "out")):
            for name in names:
                if name != "runner.log":
                    with open(os.path.join(root, name), errors="replace") as fh:
                        self.assertNotIn("never-shown-anywhere", fh.read(), name)
        self.assertNotIn("never-shown-anywhere", p.stdout + p.stderr)


class Devices(unittest.TestCase):
    def test_a_device_another_run_holds_is_refused_and_listed_as_in_use(self):
        w = World(self, sleep=2)
        first = subprocess.Popen([sys.executable, TOOL, "run", "--device", SIM, "--app-id", "example.demo.app", "--out",
                                  os.path.join(w.dir, "one"), w.flows], env=w.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(first.wait)
        deadline = time.time() + 10
        while time.time() < deadline and not os.path.exists(os.path.join(w.dir, "maestro.log")):
            time.sleep(0.05)
        listed = w.tool("devices")
        self.assertIn("IN USE %s" % SIM, listed.stdout, listed.stderr)
        self.assertIn("FREE emulator-5554", listed.stdout)
        second = w.run(out="two")
        self.assertEqual(second.returncode, 1, second.stdout)
        self.assertIn("is in use by", second.last)
        self.assertIn("state=running", w.tool("status", "--out", os.path.join(w.dir, "one")).stdout)
        first.wait()
        self.assertIn("state=finished code=0", w.tool("status", "--out", os.path.join(w.dir, "one")).stdout)
        self.assertEqual(w.run(out="three").returncode, 0)          # the lock went with the process

    def test_a_persons_phone_is_used_only_when_named_and_an_app_not_installed_is_refused(self):
        w = World(self)
        p = w.run(device="00008120-001A2B3C4D5E6F70")
        self.assertEqual(p.returncode, 1)
        self.assertIn("A person's phone is used only when the user names it", p.last)
        self.assertEqual(w.runner_calls(), [])
        p = w.tool("run", "--device", "00008120-001A2B3C4D5E6F70", "--real-device", "--app-id", "example.demo.app",
                   "--out", os.path.join(w.dir, "phone"), w.flows)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        w = World(self, apps=[])
        p = w.run(device="emulator-5554")
        self.assertEqual(p.returncode, 1)
        self.assertIn("is not installed on emulator-5554", p.last)
        w = World(self, starting=["emulator-5554"])
        self.assertIn("not a running simulator or emulator", w.run(device="emulator-5554").last)

    def test_each_run_has_a_folder_of_its_own_and_a_run_that_died_is_not_called_finished(self):
        w = World(self)
        self.assertEqual(w.run().returncode, 0)
        p = w.run()
        self.assertEqual(p.returncode, 1)
        self.assertIn("already holds a run", p.last)
        os.makedirs(os.path.join(w.dir, "dead"))
        with open(os.path.join(w.dir, "dead", "state.json"), "w") as fh:
            json.dump({"state": "running", "pid": 999999, "started": "then"}, fh)
        self.assertIn("state=died", w.tool("status", "--out", os.path.join(w.dir, "dead")).stdout)


class Pages(unittest.TestCase):
    PAGES = [os.path.join(PACK, "README.md"), os.path.join(PACK, "run-maestro", "SKILL.md")]

    def test_the_runner_page_is_a_skill_and_the_pages_hold_no_projects_facts_and_no_ai_tool(self):
        prose.check_skill_format(self, os.path.join(PACK, "run-maestro"))
        prose.check_no_project_facts(self, self.PAGES)
        prose.check_plain_words(self, self.PAGES)

    def test_every_name_they_use_exists(self):
        prose.check_commands(self, self.PAGES)
        prose.check_settings(self, self.PAGES)
        prose.check_keys(self, self.PAGES)
        prose.check_rulebook_sections(self, self.PAGES)

    def test_the_tool_uses_the_standard_library_only(self):
        import ast
        with open(TOOL) as fh:
            tree = ast.parse(fh.read())
        names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        standard = set(getattr(sys, "stdlib_module_names", ())) or {
            "argparse", "datetime", "errno", "fcntl", "glob", "json", "os", "re", "subprocess", "sys", "tempfile", "xml"}
        self.assertLessEqual(names, standard)


if __name__ == "__main__":
    unittest.main()
