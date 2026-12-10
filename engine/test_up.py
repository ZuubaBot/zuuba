"""Bringing Zuuba up on a machine (up.py), and what each driver does for it.

The contract: one command does every step and can be run again at any time,
leaving one Zuuba session and never two; --check changes nothing, anywhere,
and says what each step finds; the chat channel's secret and a pairing code
are only ever typed at the machine's own terminal, and the secret is kept
only where the bridge reads it; nothing of the user's own (a skill, a hook, a
program, a project's git hooks) is ever replaced; a checkout is only ever
pulled fast-forward; and the watcher is proven from the background job runner.

No test here can reach the real home folder or the real tools. Every command
runs with HOME in a temporary folder, with a PATH that holds only stand-ins
and the system's own folders, and with none of the AI tool's own settings
passed on (`seal`). Driver functions are called in a process of their own
under that same environment, never inside the test process. The last class
checks all of that, and the module checks at its end that nothing of a test's
turned up in the real home folder.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import hashlib
import http.server
import json
import os
import pty
import shutil
import subprocess
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as k  # noqa: E402
from testkit import T0, World, git, plus  # noqa: E402

MANAGER = "zuuba-demo"
PLUGIN = "telegram@claude-plugins-official"
SECRET = "424242:AAsecretSECRETsecret_42"
REAL_HOME = os.path.expanduser("~")
SYSTEM_PATH = ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]

# The AI tool, as far as bringing a machine up asks it. What it should do is
# read from files in its folder, so a watcher started by the stand-in job
# runner meets the same tool. Everything else goes to the sessions stand-in.
STUB_TOOL = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
there = lambda name: os.path.exists(os.path.join(d, name))
def log():
    with open(os.path.join(d, "calls.log"), "a") as f:
        f.write(json.dumps(args) + "\n")
def settings(change):
    path = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.environ["HOME"], ".claude"), "settings.json")
    try:
        data = json.load(open(path))
    except (OSError, ValueError):
        data = {}
    change(data)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(data, open(path, "w"))
plugins = os.path.join(d, "plugins.txt")
listed = open(plugins).read().split() if os.path.exists(plugins) else []
if args == ["--version"]:
    print("9.9.9 (Stand-in)"); sys.exit(0)
if args[:2] == ["auth", "status"]:
    log(); sys.exit(1 if there("signed-out") else 0)
if args == ["update"]:
    log()
    if there("update-fails"):
        print("could not reach the update server", file=sys.stderr); sys.exit(1)
    print("Stand-in is up to date (9.9.9)"); sys.exit(0)
if args[:2] == ["plugin", "list"]:
    print("\n".join(listed)); sys.exit(0)
if args[:3] == ["plugin", "marketplace", "add"]:
    log(); open(os.path.join(d, "marketplace-added"), "w").write(args[3]); sys.exit(0)
if args[:2] == ["plugin", "install"]:
    log()
    if there("no-marketplace") and not there("marketplace-added"):
        print("marketplace not found", file=sys.stderr); sys.exit(1)
    open(plugins, "a").write(args[2] + "\n")
    settings(lambda s: s.setdefault("enabledPlugins", {}).__setitem__(args[2], True)); sys.exit(0)
if args[:2] == ["plugin", "disable"]:
    log()
    if there("disable-fails"):
        print("managed settings forbid that", file=sys.stderr); sys.exit(1)
    settings(lambda s: s.setdefault("enabledPlugins", {}).__setitem__(args[2], False)); sys.exit(0)
os.execv(sys.executable, [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tool-sessions")] + args)
'''

# The code host's tool: signed in unless told otherwise, and what it says of the repository itself.
STUB_HOST = r'''#!/usr/bin/env python3
import os, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
if args[:2] == ["auth", "status"]:
    sys.exit(1 if os.path.exists(os.path.join(d, "host-signed-out")) else 0)
if args[:1] == ["api"] and len(args) == 2 and args[1].count("/") == 2 and os.path.exists(os.path.join(d, "repository.json")):
    print(open(os.path.join(d, "repository.json")).read()); sys.exit(0)
os.execv(sys.executable, [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "host-changes")] + args)
'''

# The background job runner. `kickstart` runs the watcher the way a loaded job
# would, when the file job-runs says the job works there.
STUB_JOBS = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "jobs.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
loaded = os.path.join(d, "job-loaded")
if args[:1] == ["bootstrap"]:
    open(loaded, "w").close(); sys.exit(0)
if args[:1] == ["bootout"]:
    sys.exit(0)
if args[:1] == ["print"]:
    sys.exit(0 if os.path.exists(loaded) else 113)
if args[:1] == ["kickstart"]:
    if os.path.exists(os.path.join(d, "job-runs")):
        subprocess.run([sys.executable, os.environ["STUB_ZUUBA"], "watch"], capture_output=True)
    sys.exit(0)
sys.exit(3)
'''

# The machine's package manager: installing a package puts its program on PATH.
STUB_PACKAGES = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "packages.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
if args[:1] == ["install"] and not os.path.exists(os.path.join(d, "packages-fail")):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), args[-1].rsplit("/", 1)[-1])
    open(path, "w").write("#!/bin/sh\necho 1.0.0\n"); os.chmod(path, 0o755); sys.exit(0)
print("no formula by that name", file=sys.stderr); sys.exit(1)
'''
NEVER = "#!/bin/sh\necho \"a test reached for $0\" >&2\nexit 97\n"


def seal(box):
    """Cut a test machine off from the real one. Only what a test set itself
    is passed on; HOME is the machine's own temporary one; PATH holds its
    stand-ins, its own bin folder and the system's folders, where none of the
    tools a machine is brought up with live."""
    keep = {key: value for key, value in box.env.items()
            if key.startswith(("ZUUBA_", "STUB_", "GIT_")) or key in ("TELEGRAM_STATE_DIR", "TMPDIR", "LANG")}
    # The system's own Python keeps compiled files under the home folder; told not to, a
    # run that changes nothing leaves that folder exactly as it was.
    box.env = dict(keep, HOME=box.user_home, STUB_ZUUBA=k.ZUUBA, PYTHONDONTWRITEBYTECODE="1",
                   PATH=os.pathsep.join([box.bin, os.path.join(box.user_home, ".local", "bin")] + SYSTEM_PATH))
    return box


def stand_ins(box, program=True):
    k.write_stub(os.path.join(box.bin, "tool-sessions"), k.STUB_AI_NUMBERED)
    k.write_stub(os.path.join(box.bin, "claude"), STUB_TOOL)
    k.write_stub(os.path.join(box.bin, "host-changes"), k.STUB_GH)
    k.write_stub(os.path.join(box.bin, "gh"), STUB_HOST)
    k.write_stub(os.path.join(box.bin, "brew"), STUB_PACKAGES)
    k.write_stub(os.path.join(box.bin, "launchctl-stand-in"), STUB_JOBS)
    # By their real names these must never run in a test, whatever a test forgets to set.
    for name in ("launchctl", "caffeinate"):
        k.write_stub(os.path.join(box.bin, name), NEVER)
    if program:
        k.write_stub(os.path.join(box.bin, "bun"), "#!/bin/sh\necho 1.0.0\n")
    return seal(box)


def machine(world, name="maca", secret=True, **more):
    """One of the project's machines, not yet brought up: sealed, with its
    stand-ins, and (unless told otherwise) the chat channel's secret already
    saved there."""
    box = stand_ins(world.machine(name, install=False), **more)
    if secret:
        chat(box, token=SECRET)
    return box


def chat(box, token=None, access=None):
    folder = os.path.join(box.dir, "telegram")
    os.makedirs(folder, exist_ok=True)
    if token:
        with open(os.path.join(folder, ".env"), "w") as fh:
            fh.write("TELEGRAM_BOT_TOKEN=%s\n" % token)
    if access is not None:
        with open(os.path.join(folder, "access.json"), "w") as fh:
            json.dump(access, fh)
    return folder


def pending(code, sender="4125"):
    ms = int(time.time() * 1000)
    return {"dmPolicy": "pairing", "allowFrom": [], "groups": {}, "pending": {
        code: {"senderId": sender, "chatId": sender, "createdAt": ms, "expiresAt": ms + 3600_000, "replies": 1}}}


def touch(box, name, text=""):
    with open(os.path.join(box.dir, name), "w") as fh:
        fh.write(text)


def user(box, *parts):
    return os.path.join(box.user_home, *parts)


def settings(box, data=None):
    path = user(box, ".claude", "settings.json")
    if data is not None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data, indent=2))
    with open(path) as fh:
        return json.load(fh)


def rows(result, step=None):
    return {r["what"]: r for r in result.json["steps"] if step in (None, r["step"])}


def states(result):
    return {r["what"]: r["state"] for r in result.json["steps"]}


def snapshot(folder, skip=("calls.log", "argv0.log", "gh.log", "jobs.log", "packages.log")):
    """Every file and link under `folder` with what it holds: a run that
    changes nothing leaves this as it was. The stand-ins' own logs of what
    they were asked are left out."""
    found = {}
    for where, folders, files in os.walk(folder):
        for name in folders + files:
            path = os.path.join(where, name)
            if name in skip:
                continue
            if os.path.islink(path):
                found[path] = "link " + os.readlink(path)
            elif os.path.isfile(path):
                with open(path, "rb") as fh:
                    found[path] = hashlib.sha256(fh.read()).hexdigest()
            else:
                found[path] = "folder"
    return found


def call(box, driver, function, *args, **env):
    """One driver function, run in a process of its own under the machine's
    sealed environment: never in the test's own process, whose HOME is real."""
    code = "\n".join([
        "import importlib.util, json, sys",
        "spec = importlib.util.spec_from_file_location('driver', sys.argv[1])",
        "driver = importlib.util.module_from_spec(spec); spec.loader.exec_module(driver)",
        "try:",
        "    print(json.dumps({'answer': getattr(driver, sys.argv[2])(*json.loads(sys.argv[3]))}))",
        "except Exception as e:",
        "    print(json.dumps({'raised': type(e).__name__, 'said': str(e)}))"])
    full = {name: value for name, value in dict(box.env, **env).items() if value is not None}
    p = subprocess.run([sys.executable, "-c", code, os.path.join(k.ROOT, "drivers", driver, "driver.py"), function,
                        json.dumps(args)], env=full, cwd=box.dir, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    answer = json.loads(p.stdout)
    return answer["answer"] if "answer" in answer else answer


def at_terminal(box, args, answers, **env):
    """Run a command with a terminal as its input. `answers` is a list of
    (what the command prints before it waits, what the user then types).
    Returns the result, and everything the terminal showed back of what was
    typed. The terminal's own side is read all the while, as a real one's is."""
    full = {name: value for name, value in dict(box.env, **env).items() if value is not None}
    theirs, ours = pty.openpty()
    p = subprocess.Popen([sys.executable, k.ZUUBA] + list(args), cwd=box.repo, env=full, stdin=ours,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    os.close(ours)
    shown = []

    def screen():
        while True:
            try:
                chunk = os.read(theirs, 4096)
            except OSError:
                return
            if not chunk:
                return
            shown.append(chunk)
    watching = threading.Thread(target=screen, daemon=True)
    watching.start()
    said, seen = b"", 0
    try:
        for marker, typed in answers:
            while marker.encode() not in said[seen:]:
                chunk = os.read(p.stderr.fileno(), 4096)
                if not chunk:
                    raise AssertionError("it never asked %r; it said:\n%s" % (marker, said.decode()))
                said += chunk
            seen = len(said)
            time.sleep(0.3)   # the prompt is out; give it the moment it takes to stop showing what is typed
            os.write(theirs, typed.encode() + b"\n")
        out, rest = p.communicate(timeout=240)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        watching.join(timeout=5)
        os.close(theirs)
        p.stdout.close()
        p.stderr.close()
    result = k.Result(subprocess.CompletedProcess(args, p.returncode, out.decode(), (said + rest).decode()))
    return result, b"".join(shown).decode(errors="replace")


def manager_starts(box):
    return [c for c in box.calls() if "--bg" in c and "/zuuba run" in c]


def traces():
    """Whatever a test here would leave in the real home folder if it ever
    got there: each is named for the invented project or points into this
    checkout."""
    found = []
    for path in (os.path.join(REAL_HOME, ".zuuba", "demo"),
                 os.path.join(REAL_HOME, "Library", "LaunchAgents", "zuuba.demo.watch.plist")):
        if os.path.lexists(path):
            found.append(path)
    for folder in (os.path.join(REAL_HOME, ".claude", "skills"), os.path.join(REAL_HOME, ".local", "bin")):
        for name in os.listdir(folder) if os.path.isdir(folder) else []:
            path = os.path.join(folder, name)
            if os.path.islink(path) and os.path.realpath(path).startswith(k.ROOT + os.sep):
                found.append(path)
    try:
        with open(os.path.join(REAL_HOME, ".claude", "settings.json")) as fh:
            if k.ROOT in fh.read():
                found.append("the real settings file names this checkout")
    except OSError:
        pass
    return sorted(found)


BEFORE = None


def setUpModule():
    global BEFORE
    # The sealed PATH has the system's folders and nothing else: git must be in one of them.
    if not shutil.which("git", path=os.pathsep.join(SYSTEM_PATH)):
        raise unittest.SkipTest("git is not in %s, and these tests run with no other folder on PATH"
                                % os.pathsep.join(SYSTEM_PATH))
    BEFORE = traces()


def tearDownModule():
    assert traces() == BEFORE, "a test wrote into the real home folder: %s" % sorted(set(traces()) - set(BEFORE))


class Check(unittest.TestCase):
    def test_check_changes_nothing_anywhere_and_says_what_each_step_finds(self):
        w = World(self)
        a = machine(w, secret=False, program=False)
        before, origin = snapshot(a.dir), snapshot(w.origin)
        r = a.at(T0, "up", "--check", "--name", "maca")
        self.assertEqual(r.status, 0, r)
        self.assertEqual((snapshot(a.dir), snapshot(w.origin)), (before, origin))
        self.assertFalse(os.path.exists(a.home), "not even Zuuba's own state folder is made")
        self.assertEqual([c for c in a.calls() if c[0] in ("update", "plugin", "stop") or "--bg" in c], [])
        self.assertFalse(os.path.exists(os.path.join(a.dir, "packages.log")))
        self.assertEqual((r.json["ok"], r.json["check"], r.json["ready"]), (True, True, False))
        self.assertEqual(sorted({s["step"] for s in r.json["steps"]}),
                         ["chat", "command", "hooks", "machine", "machines", "pairing", "restart", "skills", "tools"])
        self.assertEqual(states(r), {
            "the AI tool": "ok", "the code host's tool": "ok", "the zuuba command": "would", "this Python's certificates": "ok",
            "the manager's skill and the playbooks": "would", "the AI tool's hooks": "would", "git's own hooks": "would",
            "this machine": "would", "the watcher": "would", "messages between machines": "would",
            "the program bun": "would", "the chat bridge": "would", "the bridge in other sessions": "would",
            "the chat channel's secret": "would", "the Zuuba session": "ok", "your phone": "ok"})
        self.assertRegex(rows(r)["the chat channel's secret"]["found"], "no bot token is saved.*would ask")
        # What it prints as it goes is for the person at the terminal; the answer is the JSON.
        self.assertRegex(r.stderr, r"zuuba up: would +the zuuba command: zuuba is not on PATH")

    def test_on_a_machine_that_is_up_a_check_finds_everything_in_place(self):
        w = World(self)
        a = machine(w)
        chat(a, access={"dmPolicy": "allowlist", "allowFrom": ["777"]})
        self.assertEqual(a.at(T0, "up", "--name", "maca").status, 0)
        before = snapshot(a.dir)
        r = a.at(plus(1), "up", "--check")
        self.assertEqual((r.status, r.json["ready"]), (0, True), r)
        self.assertEqual(set(states(r).values()), {"ok"}, states(r))
        self.assertRegex(rows(r)["the Zuuba session"]["found"], "Would stop Zuuba abcd0001 and start a fresh one")
        self.assertEqual(snapshot(a.dir), before)
        self.assertEqual(len(manager_starts(a)), 1)

    def test_a_check_says_which_name_is_needed_and_refuses_one_the_profile_does_not_list(self):
        w = World(self)
        a = machine(w)
        r = a.run("up", "--check")
        self.assertRegex(rows(r)["this machine"]["found"], "run this with --name, one of maca, macb")
        self.assertEqual(rows(r)["this machine"]["state"], "todo")
        self.assertRegex(rows(a.run("up", "--check", "--name", "tower"))["this machine"]["found"],
                         "tower is not in the profile's machines list")


class Up(unittest.TestCase):
    def test_one_command_brings_a_machine_up_from_nothing(self):
        w = World(self)
        a = machine(w, program=False)
        r = a.at(T0, "up", "--name", "maca")
        self.assertEqual((r.status, r.json["ok"], r.json["machine"], r.json["stopped_at"]), (0, True, "maca", None), r)
        # The command, where every shell finds it.
        self.assertEqual(os.path.realpath(user(a, ".local", "bin", "zuuba")), os.path.join(k.ROOT, "bin", "zuuba"))
        # The manager's skill and every shipped playbook, where the AI tool looks for skills.
        skills = user(a, ".claude", "skills")
        self.assertEqual(os.path.realpath(os.path.join(skills, "zuuba")), os.path.join(k.ROOT, "hats", "zuuba"))
        shipped = sorted(n for n in os.listdir(os.path.join(k.ROOT, "playbooks"))
                         if os.path.isfile(os.path.join(k.ROOT, "playbooks", n, "SKILL.md")))
        self.assertEqual(sorted(os.listdir(skills)), sorted(shipped + ["zuuba"]))
        self.assertTrue(all(os.path.islink(os.path.join(skills, n)) for n in os.listdir(skills)))
        # The AI tool's hooks, with this checkout's path; the bridge off for every other session.
        wired = settings(a)
        commands = [h["command"] for groups in wired["hooks"].values() for g in groups for h in g["hooks"]]
        self.assertEqual(sorted(commands), sorted('"%s/drivers/claude-code/hooks/%s"' % (k.ROOT, n)
                                                  for n in ("answer_hook.py", "answer_hook.py",
                                                            "change_guard.py", "session_start.py")))
        self.assertIs(wired["enabledPlugins"][PLUGIN], False)
        self.assertIs(wired["remoteControlAtStartup"], True)       # the profile lists more than one machine
        self.assertIn(["plugin", "install", PLUGIN], a.calls())
        with open(os.path.join(a.dir, "packages.log")) as fh:
            self.assertEqual([json.loads(line) for line in fh], [["install", "-q", "oven-sh/bun/bun"]])
        # git's hooks; the machine file and the watcher; the manager, once, on the lease.
        self.assertEqual(git(a.repo, "config", "--get", "core.hooksPath"), os.path.join(k.ROOT, "guards", "git-hooks"))
        self.assertEqual(a.state("machine.json")["name"], "maca")
        with open(os.path.join(a.dir, "LaunchAgents", "zuuba.demo.watch.plist")) as fh:
            # The watcher's sessions find the command where it was linked.
            self.assertIn(user(a, ".local", "bin"), fh.read())
        self.assertEqual((w.lease()["holder"], a.names(), len(manager_starts(a))), ("maca", [MANAGER], 1))
        self.assertEqual(states(r), {
            "the AI tool": "ok", "the code host's tool": "ok", "the zuuba command": "changed", "this Python's certificates": "ok",
            "the manager's skill and the playbooks": "changed", "the AI tool's hooks": "changed",
            "git's own hooks": "changed", "this machine": "changed", "the watcher": "ok",
            "messages between machines": "changed", "the program bun": "changed", "the chat bridge": "changed",
            "the bridge in other sessions": "changed", "the chat channel's secret": "ok",
            "the Zuuba session": "changed", "the watcher, from the job runner": "warn", "your phone": "todo"})
        self.assertEqual(rows(r)["the Zuuba session"]["found"], "No Zuuba was running, started abcd0001")
        # With no terminal nobody is asked for a code: the one thing left is the user's, and it says how.
        self.assertRegex(r.json["next"][0], "not paired yet.*send your bot any message.*zuuba pair <code>")
        self.assertEqual(r.json["attach"], "claude attach zuuba-demo")

    def test_run_again_it_replaces_the_session_never_leaves_two_and_changes_nothing_else(self):
        w = World(self)
        a = machine(w)
        a.at(T0, "up", "--name", "maca")
        first = (json.dumps(settings(a), sort_keys=True), sorted(os.listdir(user(a, ".claude", "skills"))))
        r = a.at(plus(3), "up")
        self.assertEqual(r.status, 0, r)
        self.assertEqual(rows(r)["the Zuuba session"]["found"], "Stopped old Zuuba abcd0001, started new abcd0002")
        self.assertEqual([s["id"] for s in a.sessions()], ["abcd0002"])
        calls = a.calls()
        self.assertLess(next(i for i, c in enumerate(calls) if c[0] == "stop"),
                        max(i for i, c in enumerate(calls) if "/zuuba run" in c))
        self.assertEqual({what: state for what, state in states(r).items() if state not in ("ok",)},
                         {"the Zuuba session": "changed", "the watcher, from the job runner": "warn", "your phone": "todo"})
        self.assertEqual((json.dumps(settings(a), sort_keys=True), sorted(os.listdir(user(a, ".claude", "skills")))), first)
        self.assertEqual(sum(1 for c in a.calls() if c[:2] == ["plugin", "install"]), 1)
        # Same lease, same term: a run of this never looks like a takeover to the other machines.
        self.assertEqual((w.lease()["holder"], w.lease()["term"]), ("maca", 1))

    def test_a_machine_that_is_not_in_charge_stands_by_with_no_session(self):
        w = World(self)
        a, b = machine(w), machine(w, "macb")
        a.at(T0, "up", "--name", "maca")
        r = b.at(plus(1), "up", "--name", "macb")
        self.assertEqual(r.status, 0, r)
        self.assertEqual((b.names(), manager_starts(b), w.lease()["holder"]), ([], [], "maca"))
        self.assertEqual(states(r)["the Zuuba session"], "ok")
        self.assertRegex(rows(r)["the Zuuba session"]["found"], "this machine stands by and its watcher carries out")
        self.assertRegex(rows(r)["this machine"]["found"], "is macb, a machine that stands by")
        self.assertRegex(rows(r)["your phone"]["found"], "does not run the manager now")
        self.assertIs(settings(b)["remoteControlAtStartup"], True)
        self.assertIsNone(r.json["attach"])

    def test_with_one_machine_in_the_profile_nothing_is_done_about_messages_between_machines(self):
        w = World(self, **{"machines.list": [{"name": "maca", "type": "macos", "max_workers": 3, "max_worktrees": 9,
                                              "min_free_memory_percent": 15, "check_slots": 2, "lanes": []}]})
        a = machine(w)
        r = a.at(T0, "up", "--name", "maca")
        self.assertEqual(r.status, 0, r)
        self.assertNotIn("messages between machines", states(r))
        self.assertNotIn("remoteControlAtStartup", settings(a))

    def test_before_the_project_has_a_profile_it_does_what_needs_none_and_says_what_comes_next(self):
        d = k.tmp(self, "zuuba-new-")
        repo = os.path.join(d, "repo")
        os.makedirs(repo)
        git(repo, "init", "-q")
        a = stand_ins(k.Box(d, repo, "maca"))
        r = a.run("up")
        self.assertEqual((r.status, r.json["ok"], r.json["ready"], r.json["project"]), (0, True, False, None), r)
        self.assertEqual(sorted({s["step"] for s in r.json["steps"]}), ["command", "hooks", "skills", "tools"])
        self.assertTrue(os.path.islink(user(a, ".claude", "skills", "setup")))
        self.assertTrue(os.path.islink(user(a, ".local", "bin", "zuuba")))
        self.assertRegex(r.json["next"][-1], "no profile yet.*playbook is named setup.*run this again with --name")
        self.assertFalse(os.path.exists(a.home))
        self.assertEqual([c for c in a.calls() if "--bg" in c or c[0] == "plugin"], [])
        # There is one AI tool to choose from; a name Zuuba has no driver for is refused.
        self.assertEqual(a.run("up", "--tool", "abacus").status, 2)
        outside = subprocess.run([sys.executable, k.ZUUBA, "up"], cwd=d, env=dict(a.env, ZUUBA_HOME=""),
                                 capture_output=True, text=True)
        self.assertEqual(outside.returncode, 2)
        self.assertRegex(outside.stdout, "inside the project's checkout")

    def test_a_tool_that_is_missing_or_signed_out_stops_the_run_before_anything_is_changed(self):
        w = World(self)
        for broken, name in (("signed-out", "maca"), ("host-signed-out", "macb"), ("no-tool", "macc")):
            a = machine(w, name)
            if broken == "no-tool":
                os.unlink(os.path.join(a.bin, "claude"))
                a.env["ZUUBA_CLAUDE"] = "claude"
            else:
                touch(a, broken)
            before = snapshot(a.user_home)
            r = a.at(T0, "up", "--name", name)
            self.assertEqual((r.status, r.json["ok"], r.json["stopped_at"]), (1, False, "tools"), r)
            self.assertEqual(snapshot(a.user_home), before, broken)
            with open(os.path.join(a.repo, ".git", "config")) as fh:
                self.assertNotIn("hooksPath", fh.read())
            self.assertFalse(os.path.exists(os.path.join(a.home, "machine.json")))
            self.assertRegex(r.json["next"][0], {"signed-out": "not signed in: run claude auth login",
                                                 "host-signed-out": "code host's tool is not signed in",
                                                 "no-tool": "Claude Code is not installed"}[broken])

    def test_a_profile_that_is_not_valid_is_named_and_no_machine_is_set_up_on_it(self):
        w = World(self)
        a = machine(w)
        w.push_profile(**{"reach.channel": "email"})
        git(a.repo, "fetch", "-q", "origin", "main")
        r = a.at(T0, "up", "--name", "maca")
        self.assertEqual(r.status, 1)
        self.assertRegex(rows(r, "profile")["the profile"]["found"], "not valid and is not in force.*reach.channel")
        self.assertFalse(os.path.exists(os.path.join(a.home, "machine.json")))
        self.assertEqual(manager_starts(a), [])

    def test_a_machine_of_another_kind_than_the_profile_says_or_a_name_it_does_not_list_is_refused(self):
        w = World(self)
        a = machine(w)
        for args, why in ((["up", "--name", "tower"], "tower is not in the profile's machines list"),
                          (["up"], "say which machine this is: --name, one of maca, macb")):
            r = a.at(T0, *args)
            self.assertEqual((r.status, r.json["stopped_at"], [s["step"] for s in r.json["steps"]]), (1, "machine", ["machine"]), r)
            self.assertRegex(r.json["next"][-1], why)
        self.assertEqual((manager_starts(a), os.listdir(a.user_home)), ([], []), "nothing on the machine was changed")
        # A machine driver that says this machine is not its kind: the name is refused, whatever the profile says.
        code = "import sys; sys.platform = 'plan9'; sys.argv = sys.argv[1:]; import runpy; runpy.run_path(sys.argv[0], run_name='__main__')"
        p = subprocess.run([sys.executable, "-c", code, k.ZUUBA, "up", "--name", "maca"], cwd=a.repo,
                           env=dict(a.env, ZUUBA_TEST_NOW=T0), capture_output=True, text=True)
        answer = json.loads(p.stdout)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertRegex(answer["steps"][-1]["found"], "says maca is a machine of the kind macos, and this machine is not one")
        self.assertRegex(next(s["found"] for s in answer["steps"] if s["step"] == "command"), "no driver for this kind of machine")

    def test_a_restart_that_must_leave_the_running_manager_alone_is_a_failure_and_starts_nothing(self):
        w = World(self)
        a = machine(w)
        a.at(T0, "up", "--name", "maca")
        git(a.repo, "remote", "set-url", "origin", os.path.join(w.root, "gone.git"))
        r = a.at(plus(2), "up")
        self.assertEqual((r.status, states(r)["the Zuuba session"]), (1, "failed"), r)
        self.assertRegex(rows(r)["the Zuuba session"]["found"], "left the running Zuuba alone")
        self.assertEqual((a.stops(), a.names()), ([], [MANAGER]))


class TypedAtTheMachine(unittest.TestCase):
    def test_the_secret_and_the_code_are_typed_at_the_terminal_and_the_secret_is_kept_in_one_place(self):
        w = World(self)
        a = machine(w, secret=False)
        folder = chat(a, access=pending("a4f91c"))
        r, shown = at_terminal(a, ["up", "--name", "maca"], [("it is not shown): ", SECRET), ("Type the code here: ", "A4F91C")],
                               ZUUBA_TEST_NOW=T0)
        self.assertEqual((r.status, r.json["ready"]), (0, True), r)
        self.assertRegex(rows(r)["the chat channel's secret"]["found"], "saved where the bridge keeps it and nowhere else")
        self.assertEqual(rows(r)["your phone"]["state"], "changed")
        self.assertRegex(r.stderr, "open a chat with @BotFather and send /newbot")
        # One place, readable by the user alone.
        env = os.path.join(folder, ".env")
        with open(env) as fh:
            self.assertEqual(fh.read(), "TELEGRAM_BOT_TOKEN=%s\n" % SECRET)
        self.assertEqual(os.stat(env).st_mode & 0o777, 0o600)
        # Nowhere else: not in what it printed, not on the terminal, not in any other file it wrote.
        self.assertNotIn(SECRET, r.stdout + r.stderr)
        self.assertNotIn(SECRET, shown)
        self.assertIn("A4F91C", shown, "the terminal did show what was typed in the open")
        holders = []
        for where, _folders, files in os.walk(w.root):
            for name in files:
                with open(os.path.join(where, name), "rb") as fh:
                    if SECRET.encode() in fh.read():
                        holders.append(os.path.join(where, name))
        self.assertEqual(holders, [env])
        # Paired by the code typed here, and locked to those approved.
        with open(os.path.join(folder, "access.json")) as fh:
            access = json.load(fh)
        self.assertEqual((access["allowFrom"], access["dmPolicy"]), (["4125"], "allowlist"))
        self.assertEqual(len(manager_starts(a)), 1)

    def test_with_no_terminal_nothing_is_asked_nothing_is_read_and_no_session_starts(self):
        w = World(self)
        a = machine(w, secret=False)
        folder = chat(a, access=pending("a4f91c"))
        p = subprocess.run([sys.executable, k.ZUUBA, "up", "--name", "maca"], cwd=a.repo, env=dict(a.env, ZUUBA_TEST_NOW=T0),
                           input="%s\na4f91c\n" % SECRET, capture_output=True, text=True)
        r = k.Result(p)
        self.assertEqual((r.status, r.json["ok"], r.json["stopped_at"]), (1, False, "chat"), r)
        self.assertRegex(r.json["next"][-1], "only ever typed at the machine: run this again in a terminal there")
        self.assertFalse(os.path.exists(os.path.join(folder, ".env")))
        self.assertEqual((manager_starts(a), w.lease()), ([], None))
        # With the secret in place, a code that is waiting is still not taken from anything but a terminal.
        chat(a, token=SECRET)
        p = subprocess.run([sys.executable, k.ZUUBA, "up"], cwd=a.repo, env=dict(a.env, ZUUBA_TEST_NOW=plus(1)),
                           input="a4f91c\n", capture_output=True, text=True)
        self.assertEqual((p.returncode, states(k.Result(p))["your phone"]), (0, "todo"))
        with open(os.path.join(folder, "access.json")) as fh:
            self.assertEqual(json.load(fh)["allowFrom"], [])

    def test_neither_can_be_handed_over_on_the_command_line(self):
        w = World(self)
        a = machine(w, secret=False)
        for flag in ("--secret", "--token", "--code", "--pair"):
            self.assertEqual(a.run("up", "--name", "maca", flag, "x").status, 2, flag)

    def test_a_secret_the_channel_refuses_is_a_failure_and_one_it_accepts_is_named(self):
        asked = []

        class Channel(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append(self.path)
                good = self.path == "/bot%s/getMe" % SECRET
                self.send_response(200 if good else 401)
                self.end_headers()
                self.wfile.write(json.dumps({"ok": True, "result": {"username": "demo_bot"}} if good
                                            else {"ok": False}).encode())

            def log_message(self, *_args):
                pass
        server = http.server.HTTPServer(("127.0.0.1", 0), Channel)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        real = dict(ZUUBA_NO_NOTIFY=None, ZUUBA_TELEGRAM_API="http://127.0.0.1:%d" % server.server_address[1])
        w = World(self)
        a = machine(w, secret=False)
        chat(a, access={"dmPolicy": "allowlist", "allowFrom": ["777"]})
        bad, _shown = at_terminal(a, ["up", "--name", "maca"], [("it is not shown): ", "111:wrong")], ZUUBA_TEST_NOW=T0, **real)
        self.assertEqual((bad.status, bad.json["stopped_at"]), (1, "chat"), bad)
        self.assertRegex(rows(bad)["the chat channel's secret"]["found"], "Telegram refused the bot token")
        self.assertEqual(manager_starts(a), [])
        junk, _shown = at_terminal(a, ["up"], [("it is not shown): ", "not a token")], ZUUBA_TEST_NOW=T0, **real)
        self.assertRegex(rows(junk)["the chat channel's secret"]["found"], "nothing was saved: a bot token is a number")
        good, _shown = at_terminal(a, ["up"], [("it is not shown): ", SECRET)], ZUUBA_TEST_NOW=T0, **real)
        self.assertEqual(good.status, 0, good)
        self.assertRegex(rows(good)["the chat channel's secret"]["found"], "the channel answers as @demo_bot")
        self.assertRegex(rows(a.run("up", "--check", **real))["the chat channel's secret"]["found"], "answers as @demo_bot")
        # When the channel cannot be asked at all, a saved secret is not thrown into doubt.
        server.shutdown()
        server.server_close()
        self.assertEqual(call(a, "telegram", "secret_status", os.path.join(a.dir, "telegram"), **real),
                         {"ok": None, "account": None, "problem": "Telegram could not be reached to check the bot token"})
        # Asked only when there is something to check: never for the words it shows the user.
        self.assertEqual(len(asked), 5)

    def test_three_codes_that_are_not_accepted_leave_the_phone_unpaired_and_say_how_to_do_it_later(self):
        w = World(self)
        a = machine(w)
        folder = chat(a, access=pending("a4f91c"))
        r, _shown = at_terminal(a, ["up", "--name", "maca"], [("Type the code here: ", "c0ffee"), ("Type the code here: ", "nope"),
                                                             ("Type the code here: ", "")], ZUUBA_TEST_NOW=T0)
        self.assertEqual((r.status, states(r)["your phone"]), (0, "todo"), r)
        self.assertRegex(r.stderr, "that code is not pending")
        self.assertRegex(r.stderr, "a pairing code is 6 letters and digits")
        with open(os.path.join(folder, "access.json")) as fh:
            self.assertEqual(json.load(fh)["allowFrom"], [])


class JobRunner(unittest.TestCase):
    def runner(self, box):
        return dict(ZUUBA_NO_LAUNCHCTL=None, ZUUBA_LAUNCHCTL=os.path.join(box.bin, "launchctl-stand-in"), ZUUBA_JOB_WAIT_S="2")

    def asked(self, box):
        with open(os.path.join(box.dir, "jobs.log")) as fh:
            return [json.loads(line)[0] for line in fh]

    def test_the_watcher_is_run_once_by_the_job_runner_itself_and_what_it_did_is_read(self):
        w = World(self)
        a = machine(w)
        touch(a, "job-runs")
        r = a.run("up", "--name", "maca", ZUUBA_TEST_NOW=T0, **self.runner(a))
        self.assertEqual(r.status, 0, r)
        self.assertEqual(rows(r)["the watcher, from the job runner"],
                         {"step": "watcher", "what": "the watcher, from the job runner", "state": "ok",
                          "found": "it runs there; Zuuba runs on this machine"})
        self.assertEqual(self.asked(a), ["bootout", "bootstrap", "kickstart"])
        with open(os.path.join(a.home, "watch.log")) as fh:
            self.assertEqual([json.loads(line)["action"] for line in fh], ["take", "renew"])
        self.assertEqual(len(manager_starts(a)), 1)                     # the job runner's pass found it running
        self.assertRegex(rows(a.run("up", "--check", **self.runner(a)))["the watcher"]["found"], "installed: runs every 5 minutes")

        b = machine(w, "macb")
        touch(b, "job-runs")
        standby = b.run("up", "--name", "macb", ZUUBA_TEST_NOW=plus(1), **self.runner(b))
        self.assertRegex(rows(standby)["the watcher, from the job runner"]["found"], "Zuuba runs on maca and this machine stands by")

    def test_a_watcher_that_does_not_run_from_there_is_a_failure_that_says_where_to_look(self):
        w = World(self)
        a = machine(w)
        r = a.run("up", "--name", "maca", ZUUBA_TEST_NOW=T0, **self.runner(a))
        self.assertEqual((r.status, r.json["ok"]), (1, False), r)
        self.assertRegex(rows(r)["the watcher, from the job runner"]["found"], r"did not run within 2 seconds; see .*watch\.out")

    def test_a_job_file_that_is_there_but_not_loaded_is_said_so(self):
        w = World(self)
        a = machine(w)
        a.at(T0, "up", "--name", "maca")                                # loading switched off: the file is written only
        r = a.run("up", "--check", **self.runner(a))
        self.assertEqual((rows(r)["the watcher"]["state"], rows(r)["the watcher"]["found"]),
                         ("would", "installed but not loaded (would load it again)"))
        self.assertEqual(self.asked(a), ["print"])


class Skills(unittest.TestCase):
    def setUp(self):
        self.box = stand_ins(k.Box(k.tmp(self, "zuuba-drv-"), k.ROOT, "maca"))
        self.skills = {"zuuba": os.path.join(k.ROOT, "hats", "zuuba"), "ship": os.path.join(k.ROOT, "playbooks", "ship")}
        self.folder = user(self.box, ".claude", "skills")

    def test_a_skill_of_the_users_own_by_the_same_name_is_left_alone_and_said_so(self):
        os.makedirs(os.path.join(self.folder, "ship"))
        with open(os.path.join(self.folder, "ship", "SKILL.md"), "w") as fh:
            fh.write("mine\n")
        elsewhere = k.tmp(self, "zuuba-own-")
        os.symlink(elsewhere, os.path.join(self.folder, "zuuba"))        # their own link, to somewhere of their own
        answer = call(self.box, "claude-code", "install_skills", self.skills)
        self.assertEqual([r["state"] for r in answer], ["ok", "todo"])
        self.assertRegex(answer[1]["found"], "already holds a skill of your own named ship, zuuba: Zuuba's was not linked")
        with open(os.path.join(self.folder, "ship", "SKILL.md")) as fh:
            self.assertEqual(fh.read(), "mine\n")
        self.assertEqual(os.path.realpath(os.path.join(self.folder, "zuuba")), elsewhere)

    def test_a_link_from_a_checkout_of_zuuba_that_moved_is_repointed_and_one_to_a_skill_no_longer_shipped_goes(self):
        os.makedirs(self.folder)
        old = os.path.join(k.tmp(self, "zuuba-old-"), "playbooks", "ship")
        os.makedirs(old)
        os.symlink(old, os.path.join(self.folder, "ship"))
        os.symlink(os.path.join(k.ROOT, "playbooks", "no-longer-shipped"), os.path.join(self.folder, "no-longer-shipped"))
        os.symlink(k.tmp(self, "zuuba-theirs-"), os.path.join(self.folder, "theirs"))
        would = call(self.box, "claude-code", "install_skills", self.skills, True)
        self.assertEqual(would[0]["state"], "would")
        self.assertEqual(os.path.realpath(os.path.join(self.folder, "ship")), old)   # a check moved nothing
        done = call(self.box, "claude-code", "install_skills", self.skills)
        self.assertEqual(done[0]["state"], "changed")
        self.assertRegex(done[0]["found"], "linked 2 in .*removed 1 that Zuuba no longer ships .no-longer-shipped.")
        self.assertEqual(sorted(os.listdir(self.folder)), ["ship", "theirs", "zuuba"])
        self.assertEqual(os.path.realpath(os.path.join(self.folder, "ship")), self.skills["ship"])
        self.assertEqual([r["state"] for r in call(self.box, "claude-code", "install_skills", self.skills)], ["ok"])

    def test_the_ai_tools_own_setting_for_where_its_files_are_is_followed(self):
        moved = os.path.join(self.box.dir, "elsewhere")
        call(self.box, "claude-code", "install_skills", self.skills, CLAUDE_CONFIG_DIR=moved)
        self.assertEqual(sorted(os.listdir(os.path.join(moved, "skills"))), ["ship", "zuuba"])
        self.assertFalse(os.path.exists(self.folder))


class ToolSettings(unittest.TestCase):
    def setUp(self):
        self.box = stand_ins(k.Box(k.tmp(self, "zuuba-drv-"), k.ROOT, "maca"))

    def ours(self, data):
        return [h["command"] for groups in data.get("hooks", {}).values() for g in groups for h in g["hooks"]
                if "drivers/claude-code/hooks" in h["command"]]

    def test_hooks_are_added_beside_the_users_own_and_one_wired_from_another_checkout_is_replaced(self):
        mine = {"type": "command", "command": "/usr/local/bin/my-own-hook"}
        stale = {"type": "command", "command": "\"/old/place/drivers/claude-code/hooks/change_guard.py\"", "timeout": 60}
        before = {"model": "kept", "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [mine, stale]},
                                                            {"matcher": "Bash", "hooks": [dict(stale)]}],
                                             "Stop": [{"hooks": [mine]}]}}
        settings(self.box, before)
        would = call(self.box, "claude-code", "install_hooks", True)
        self.assertEqual((would[0]["state"], settings(self.box)), ("would", before))
        self.assertEqual(call(self.box, "claude-code", "install_hooks")[0]["state"], "changed")
        after = settings(self.box)
        with open(os.path.join(k.ROOT, "drivers", "claude-code", "hooks", "settings.json")) as fh:
            shipped = json.loads(fh.read().replace("/path/to/zuuba", k.ROOT))
        self.assertEqual(after["model"], "kept")
        self.assertEqual(after["hooks"]["Stop"], [{"hooks": [mine]}] + shipped["hooks"]["Stop"])
        self.assertEqual(after["hooks"]["PreToolUse"][0], {"matcher": "Bash", "hooks": [mine]})
        self.assertEqual(sorted(self.ours(after)), sorted('"%s/drivers/claude-code/hooks/%s"' % (k.ROOT, n)
                                                          for n in ("answer_hook.py", "answer_hook.py",
                                                                    "change_guard.py", "session_start.py")))
        # What was wired is the page's own settings to copy, with the path filled in and nothing else changed.
        self.assertEqual(after["hooks"]["PreToolUse"][-len(shipped["hooks"]["PreToolUse"]):],
                         shipped["hooks"]["PreToolUse"])
        self.assertEqual(after["hooks"]["SessionStart"], shipped["hooks"]["SessionStart"])
        self.assertEqual(call(self.box, "claude-code", "install_hooks")[0]["state"], "ok")
        self.assertEqual(settings(self.box), after)
        # One wired from another checkout beside the right ones would run the guard twice: it goes.
        doubled = json.loads(json.dumps(after))
        doubled["hooks"]["PreToolUse"].append({"matcher": "Bash", "hooks": [stale]})
        settings(self.box, doubled)
        self.assertEqual(call(self.box, "claude-code", "install_hooks", True)[0]["state"], "would")
        self.assertEqual(call(self.box, "claude-code", "install_hooks")[0]["state"], "changed")
        self.assertEqual(sorted(self.ours(settings(self.box))), sorted(self.ours(after)))
        # A drifted hook timeout on an existing Zuuba hook is detected and refreshed.
        drifted = json.loads(json.dumps(after))
        drifted["hooks"]["Stop"][-1]["hooks"][0]["timeout"] = 240
        settings(self.box, drifted)
        self.assertEqual(call(self.box, "claude-code", "install_hooks", True)[0]["state"], "would")
        self.assertEqual(call(self.box, "claude-code", "install_hooks")[0]["state"], "changed")
        self.assertEqual(settings(self.box)["hooks"]["Stop"][-1]["hooks"][0]["timeout"],
                         shipped["hooks"]["Stop"][0]["hooks"][0]["timeout"])

    def test_a_settings_file_that_is_not_valid_is_never_written_over(self):
        settings_path = user(self.box, ".claude", "settings.json")
        os.makedirs(os.path.dirname(settings_path))
        with open(settings_path, "w") as fh:
            fh.write("{ not json")
        for function in ("install_hooks", "link_machines"):
            answer = call(self.box, "claude-code", function)
            self.assertEqual(answer[0]["state"], "failed", function)
            self.assertRegex(answer[0]["found"], "is not valid JSON; left alone")
        with open(settings_path) as fh:
            self.assertEqual(fh.read(), "{ not json")

    def test_messages_between_machines_are_switched_on_once_and_everything_else_is_kept(self):
        settings(self.box, {"theme": "dark", "remoteControlAtStartup": False})
        self.assertEqual(call(self.box, "claude-code", "link_machines", True)[0]["state"], "would")
        self.assertIs(settings(self.box)["remoteControlAtStartup"], False)
        self.assertEqual(call(self.box, "claude-code", "link_machines")[0]["state"], "changed")
        self.assertEqual(settings(self.box), {"theme": "dark", "remoteControlAtStartup": True})
        self.assertEqual(call(self.box, "claude-code", "link_machines")[0]["state"], "ok")

    def test_the_bridge_is_installed_fetching_its_marketplace_if_need_be_and_switched_off_for_other_sessions(self):
        touch(self.box, "no-marketplace")
        would = call(self.box, "claude-code", "prepare_channel", "telegram", True)
        self.assertEqual([r["state"] for r in would], ["would", "would"])
        self.assertEqual(self.box.calls(), [])
        done = call(self.box, "claude-code", "prepare_channel", "telegram")
        self.assertEqual([r["state"] for r in done], ["changed", "changed"])
        self.assertEqual(self.box.calls(), [["plugin", "install", PLUGIN],
                                            ["plugin", "marketplace", "add", "anthropics/claude-plugins-official"],
                                            ["plugin", "install", PLUGIN], ["plugin", "disable", PLUGIN]])
        self.assertIs(settings(self.box)["enabledPlugins"][PLUGIN], False)
        self.assertEqual([r["state"] for r in call(self.box, "claude-code", "prepare_channel", "telegram")], ["ok", "ok"])
        self.assertEqual(len(self.box.calls()), 4)
        self.assertEqual(call(self.box, "claude-code", "prepare_channel", "pigeon")["raised"], "RuntimeError")

    def test_a_bridge_that_cannot_be_switched_off_for_other_sessions_is_a_failure_not_a_shrug(self):
        touch(self.box, "disable-fails")
        done = call(self.box, "claude-code", "prepare_channel", "telegram")
        self.assertEqual([r["state"] for r in done], ["changed", "failed"])
        self.assertRegex(done[1]["found"], "could not be switched off.*managed settings forbid that.*every session would read")

    def test_an_update_that_fails_is_a_note_never_a_stop(self):
        self.assertEqual(call(self.box, "claude-code", "update")[0],
                         {"what": "the AI tool's version", "state": "ok", "found": "Stand-in is up to date (9.9.9)"})
        self.assertEqual((call(self.box, "claude-code", "update", True)[0]["state"], len(self.box.calls())), ("ok", 1))
        touch(self.box, "update-fails")
        failed = call(self.box, "claude-code", "update")[0]
        self.assertEqual(failed["state"], "warn")
        self.assertRegex(failed["found"], "did not update .could not reach the update server.; carried on")


class OnTheMachine(unittest.TestCase):
    def setUp(self):
        self.box = stand_ins(k.Box(k.tmp(self, "zuuba-drv-"), k.ROOT, "maca"), program=False)
        self.target = os.path.join(k.ROOT, "bin", "zuuba")

    def test_the_command_is_linked_in_the_users_own_folder_on_path_and_found_there_afterwards(self):
        link = user(self.box, ".local", "bin", "zuuba")
        would = call(self.box, "macos", "put_on_path", "zuuba", self.target, True)
        self.assertEqual((would[0]["state"], os.path.lexists(link)), ("would", False))
        done = call(self.box, "macos", "put_on_path", "zuuba", self.target)
        self.assertEqual((done[0]["state"], done[0]["folder"], os.readlink(link)), ("changed", os.path.dirname(link), self.target))
        self.assertEqual(call(self.box, "macos", "put_on_path", "zuuba", self.target)[0]["state"], "ok")
        p = subprocess.run(["zuuba", "--help"], env=self.box.env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("up [--name NAME] [--check]", p.stdout)

    def test_with_no_folder_of_the_users_on_path_it_is_linked_and_the_user_is_told_the_one_line_to_add(self):
        path = os.pathsep.join([self.box.bin] + SYSTEM_PATH)
        done = call(self.box, "macos", "put_on_path", "zuuba", self.target, PATH=path)
        self.assertEqual(done[0]["state"], "todo")
        self.assertRegex(done[0]["found"], r"is not on your PATH\. Add this line.*export PATH=\"%s:\$PATH\""
                         % user(self.box, ".local", "bin"))
        self.assertEqual(os.readlink(user(self.box, ".local", "bin", "zuuba")), self.target)

    def test_another_program_of_that_name_is_never_replaced_and_a_link_to_a_moved_checkout_is_repointed(self):
        folder = user(self.box, ".local", "bin")
        os.makedirs(folder)
        k.write_stub(os.path.join(folder, "zuuba"), "#!/bin/sh\necho theirs\n")
        kept = call(self.box, "macos", "put_on_path", "zuuba", self.target)
        self.assertEqual(kept[0]["state"], "todo")
        self.assertRegex(kept[0]["found"], "another program named zuuba is first on PATH")
        with open(os.path.join(folder, "zuuba")) as fh:
            self.assertIn("theirs", fh.read())
        os.unlink(os.path.join(folder, "zuuba"))
        old = os.path.join(k.tmp(self, "zuuba-old-"), "bin", "zuuba")
        os.makedirs(os.path.dirname(old))
        k.write_stub(old, "#!/bin/sh\n")
        os.symlink(old, os.path.join(folder, "zuuba"))
        self.assertEqual(call(self.box, "macos", "put_on_path", "zuuba", self.target)[0]["state"], "changed")
        self.assertEqual(os.readlink(os.path.join(folder, "zuuba")), self.target)

    def test_a_missing_program_is_installed_with_the_package_manager_and_never_any_other_way(self):
        packages = {"homebrew": "oven-sh/bun/bun"}
        log = os.path.join(self.box.dir, "packages.log")
        self.assertEqual(call(self.box, "macos", "install_program", "bun", packages, True)[0]["state"], "would")
        self.assertFalse(os.path.exists(log))
        self.assertEqual(call(self.box, "macos", "install_program", "bun", packages)[0],
                         {"what": "the program bun", "state": "changed", "found": "installed oven-sh/bun/bun with Homebrew"})
        self.assertEqual(call(self.box, "macos", "install_program", "bun", packages)[0]["state"], "ok")
        with open(log) as fh:
            self.assertEqual(len(fh.readlines()), 1)
        os.unlink(os.path.join(self.box.bin, "bun"))
        touch(self.box, "packages-fail")
        failed = call(self.box, "macos", "install_program", "bun", packages)[0]
        self.assertEqual((failed["state"], failed["found"]),
                         ("failed", "Homebrew could not install oven-sh/bun/bun: no formula by that name"))
        # No package named for this machine's package manager, or no package manager: the user's to install.
        self.assertRegex(call(self.box, "macos", "install_program", "bun", {"apt": "bun"})[0]["found"],
                         "Zuuba does not know a Homebrew package for it")
        os.unlink(os.path.join(self.box.bin, "brew"))
        none = call(self.box, "macos", "install_program", "bun", packages)[0]
        self.assertEqual(none["state"], "todo")
        self.assertRegex(none["found"], "Homebrew is not installed to get it with: install bun, then run this again")

    def test_a_python_that_trusts_no_root_certificates_is_given_them_by_its_own_installer_and_no_other_way(self):
        cert = os.path.join(self.box.dir, "cert.pem")
        roots = dict(SSL_CERT_FILE=cert, SSL_CERT_DIR=os.path.join(self.box.dir, "no-certs"))
        # Trusted already: nothing to do.
        self.assertEqual(call(self.box, "macos", "trust_roots")[0]["state"], "ok")
        # Trusting none, with no installer beside it: the user's, and it says how.
        none = call(self.box, "macos", "trust_roots", **roots)[0]
        self.assertEqual((none["what"], none["state"]), ("this Python's certificates", "todo"))
        self.assertRegex(none["found"], "trusts no root certificates, so it cannot reach the chat channel.*SSL_CERT_FILE")
        # With python.org's installer beside it: a check says so, a run runs it, and once is enough.
        fixer = os.path.join(self.box.env["ZUUBA_APPLICATIONS_DIR"], "Python %d.%d" % sys.version_info[:2],
                             "Install Certificates.command")
        os.makedirs(os.path.dirname(fixer))
        k.write_stub(fixer, '#!/bin/sh\necho ran >> "%s"\ncp /etc/ssl/cert.pem "$SSL_CERT_FILE"\n'
                     % os.path.join(self.box.dir, "fixer.log"))
        self.assertEqual(call(self.box, "macos", "trust_roots", True, **roots)[0]["state"], "would")
        self.assertFalse(os.path.exists(cert))
        self.assertEqual(call(self.box, "macos", "trust_roots", **roots)[0]["state"], "changed")
        self.assertEqual(call(self.box, "macos", "trust_roots", **roots)[0]["state"], "ok")
        with open(os.path.join(self.box.dir, "fixer.log")) as fh:
            self.assertEqual(fh.read(), "ran\n")
        # An installer that fails is a failure, with what it said.
        os.unlink(cert)
        k.write_stub(fixer, "#!/bin/sh\necho no network >&2\nexit 1\n")
        failed = call(self.box, "macos", "trust_roots", **roots)[0]
        self.assertEqual(failed["state"], "failed")
        self.assertRegex(failed["found"], "did not give .* its certificates: no network")

    def test_the_secret_is_saved_beside_whatever_else_the_bridge_keeps_and_only_the_user_can_read_it(self):
        folder = chat(self.box)
        with open(os.path.join(folder, ".env"), "w") as fh:
            fh.write("TELEGRAM_ACCESS_MODE=static\nTELEGRAM_BOT_TOKEN=1:old\n")
        os.chmod(os.path.join(folder, ".env"), 0o644)
        self.assertIsNone(call(self.box, "telegram", "save_secret", " %s \n" % SECRET, folder))
        with open(os.path.join(folder, ".env")) as fh:
            self.assertEqual(fh.read(), "TELEGRAM_ACCESS_MODE=static\nTELEGRAM_BOT_TOKEN=%s\n" % SECRET)
        self.assertEqual(os.stat(os.path.join(folder, ".env")).st_mode & 0o777, 0o600)
        for junk in ("", "hello", "12:ab cd", "12:ab\nTELEGRAM_ACCESS_MODE=x"):
            self.assertEqual(call(self.box, "telegram", "save_secret", junk, folder)["raised"], "ValueError", junk)
        self.assertEqual(call(self.box, "telegram", "secret_status", os.path.join(self.box.dir, "nowhere")),
                         {"ok": False, "account": None, "problem": "no bot token is saved on this machine"})
        words = call(self.box, "telegram", "instructions", folder, "@demo_bot")
        self.assertEqual(sorted(words), ["pair", "secret"])
        self.assertRegex(words["pair"], "send @demo_bot any message")


class GitHooks(unittest.TestCase):
    def test_a_project_with_hooks_of_its_own_keeps_them_and_is_told_what_to_add(self):
        w = World(self)
        a = machine(w)
        own = os.path.join(a.repo, ".git", "hooks", "pre-commit")
        k.write_stub(own, "#!/bin/sh\nexit 0\n")
        r = a.at(T0, "up", "--name", "maca")
        row = rows(r)["git's own hooks"]
        self.assertEqual((r.status, row["state"]), (0, "todo"), r)
        self.assertRegex(row["found"], "keeps git hooks of its own in .*hooks, and they were left as they are. "
                                       "Have its commit-msg, pre-push, post-merge call the one of the same name")
        self.assertEqual(subprocess.run(["git", "-C", a.repo, "config", "--get", "core.hooksPath"],
                                        capture_output=True, env=a.env).returncode, 1)
        # Once its hooks call Zuuba's, there is nothing left to do.
        for name in ("commit-msg", "pre-push", "post-merge"):
            k.write_stub(os.path.join(a.repo, ".git", "hooks", name), "#!/bin/sh\nexec zuuba-hooks/%s \"$@\"\n" % name)
        self.assertEqual(rows(a.at(plus(1), "up"))["git's own hooks"]["state"], "ok")

    def test_a_folder_of_hooks_the_project_set_itself_is_never_pointed_elsewhere(self):
        w = World(self)
        a = machine(w)
        git(a.repo, "config", "core.hooksPath", ".husky")
        os.makedirs(os.path.join(a.repo, ".husky"))
        r = a.at(T0, "up", "--name", "maca")
        self.assertEqual(rows(r)["git's own hooks"]["state"], "todo")
        self.assertEqual(git(a.repo, "config", "--get", "core.hooksPath"), ".husky")


class Updates(unittest.TestCase):
    """A checkout is only ever pulled fast-forward, and never in a check."""

    def pull(self, path, branch, check=False):
        code = "import json, sys; sys.path.insert(0, sys.argv[1]); import up; print(json.dumps(up.pull(sys.argv[2], sys.argv[3] or None, 'it', sys.argv[4] == '1')))"
        p = subprocess.run([sys.executable, "-c", code, k.ENGINE, path, branch or "", "1" if check else "0"],
                           env=k.base_env(), capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def moved(self, w, name="b.txt"):
        git(w.seed, "pull", "-q", "origin", "main")
        with open(os.path.join(w.seed, name), "w") as fh:
            fh.write("new\n")
        git(w.seed, "add", ".")
        git(w.seed, "commit", "-q", "-m", "more")
        git(w.seed, "push", "-q", "origin", "main")
        return git(w.seed, "rev-parse", "HEAD")

    def test_a_checkout_behind_its_origin_is_pulled_and_a_check_only_says_it_would_be(self):
        w = World(self)
        a = w.machine("maca", install=False)
        start = git(a.repo, "rev-parse", "HEAD")
        self.assertRegex(self.pull(a.repo, "main")["found"], "up to date at %s" % start[:9])
        tip = self.moved(w)
        would = self.pull(a.repo, "main", check=True)
        self.assertEqual((would["state"], git(a.repo, "rev-parse", "HEAD")), ("would", start))
        self.assertEqual(git(a.repo, "rev-parse", "origin/main"), start, "a check does not even fetch")
        done = self.pull(a.repo, "main")
        self.assertEqual((done["state"], done["found"], git(a.repo, "rev-parse", "HEAD")),
                         ("changed", "pulled main: now at %s" % tip[:9], tip))
        self.assertEqual(self.pull(a.repo, "main", check=True)["state"], "ok")

    def test_a_checkout_with_another_branch_open_or_work_that_has_not_landed_is_left_where_it_is(self):
        w = World(self)
        a = w.machine("maca", install=False)
        git(a.repo, "checkout", "-q", "-b", "feature")
        tip = self.moved(w)
        other = self.pull(a.repo, "main")
        self.assertEqual((other["state"], other["found"]), ("warn", "has feature open, not main: fetched, not pulled"))
        self.assertEqual(git(a.repo, "rev-parse", "origin/main"), tip)      # so the profile in force is current
        git(a.repo, "checkout", "-q", "main")
        with open(os.path.join(a.repo, "local.txt"), "w") as fh:
            fh.write("mine\n")
        git(a.repo, "add", ".")
        git(a.repo, "commit", "-q", "-m", "not landed")
        mine = git(a.repo, "rev-parse", "HEAD")
        apart = self.pull(a.repo, "main")
        self.assertEqual((apart["state"], git(a.repo, "rev-parse", "HEAD")), ("warn", mine))
        self.assertRegex(apart["found"], "could not be pulled fast-forward .*carried on with what is checked out")

    def test_zuubas_own_checkout_follows_what_it_was_cloned_to_follow_and_stays_put_when_pinned(self):
        w = World(self)
        a = w.machine("maca", install=False)
        tip = self.moved(w)
        self.assertEqual(self.pull(a.repo, None, check=True)["state"], "would")
        self.assertEqual((self.pull(a.repo, None)["state"], git(a.repo, "rev-parse", "HEAD")), ("changed", tip))
        git(a.repo, "checkout", "-q", "--detach", "HEAD~1")
        pinned = self.pull(a.repo, None)
        self.assertEqual(pinned["state"], "ok")
        self.assertRegex(pinned["found"], "pinned at [0-9a-f]{9}: not updated")
        git(a.repo, "checkout", "-q", "-b", "mine")
        self.assertRegex(self.pull(a.repo, None)["found"], "its branch mine follows no remote branch: not updated")
        self.assertEqual(self.pull(k.tmp(self, "zuuba-plain-"), None)["state"], "warn")

    def test_when_zuuba_itself_was_updated_the_run_starts_again_on_the_new_version(self):
        # A copy of this checkout that follows an origin of its own, one commit behind it.
        d = k.tmp(self, "zuuba-self-")
        copy, origin = os.path.join(d, "zuuba"), os.path.join(d, "zuuba-origin.git")
        shutil.copytree(k.ROOT, copy, ignore=shutil.ignore_patterns(".git", "notes", "__pycache__"))
        git(d, "init", "-q", "--bare", origin)
        git(copy, "init", "-q")
        git(copy, "symbolic-ref", "HEAD", "refs/heads/main")
        git(copy, "add", "-A")
        git(copy, "commit", "-q", "-m", "one version")
        git(copy, "remote", "add", "origin", origin)
        git(copy, "push", "-q", "-u", "origin", "main")
        old = git(copy, "rev-parse", "HEAD")
        with open(os.path.join(copy, "NEWER"), "w") as fh:
            fh.write("a newer version\n")
        git(copy, "add", "-A")
        git(copy, "commit", "-q", "-m", "the next version")
        git(copy, "push", "-q", "origin", "main")
        new = git(copy, "rev-parse", "HEAD")
        git(copy, "reset", "-q", "--hard", old)
        project = os.path.join(d, "project")
        os.makedirs(project)
        git(project, "init", "-q")
        a = stand_ins(k.Box(os.path.join(d, "box"), project, "maca"))
        env = {name: value for name, value in a.env.items() if name != "ZUUBA_NO_UPDATE"}
        p = subprocess.run([sys.executable, os.path.join(copy, "bin", "zuuba"), "up"], cwd=project, env=env,
                           capture_output=True, text=True)
        r = k.Result(p)
        self.assertEqual(r.status, 0, r)
        self.assertEqual(rows(r)["Zuuba itself"], {"step": "updates", "what": "Zuuba itself", "state": "changed",
                                                   "found": "updated from %s to %s" % (old[:9], new[:9])})
        self.assertIn("starting again on the new version", r.stderr)
        self.assertEqual(r.stderr.count("the AI tool:"), 1, "the steps ran once, on the new version")
        self.assertTrue(os.path.isfile(os.path.join(copy, "NEWER")))
        self.assertEqual(os.path.realpath(user(a, ".local", "bin", "zuuba")), os.path.realpath(os.path.join(copy, "bin", "zuuba")))
        # --no-update leaves it where it is, and a check never pulls.
        git(copy, "reset", "-q", "--hard", old)
        for args, state in ((["up", "--no-update"], None), (["up", "--check"], "would")):
            p = subprocess.run([sys.executable, os.path.join(copy, "bin", "zuuba")] + args, cwd=project, env=env,
                               capture_output=True, text=True)
            self.assertEqual(states(k.Result(p)).get("Zuuba itself"), state, args)
            self.assertEqual(git(copy, "rev-parse", "HEAD"), old)


class Sealed(unittest.TestCase):
    """What makes it impossible for a test here to touch the real machine."""

    def test_every_command_a_test_runs_has_a_home_of_its_own_and_only_stand_ins_within_reach(self):
        w = World(self)
        a = machine(w)
        env = a.env
        self.assertTrue(env["HOME"].startswith(w.root + os.sep))
        self.assertNotEqual(os.path.realpath(env["HOME"]), os.path.realpath(REAL_HOME))
        self.assertNotIn("CLAUDE_CONFIG_DIR", env)
        self.assertEqual(env["ZUUBA_NO_UPDATE"], "1")
        self.assertTrue(env["ZUUBA_HOME"].startswith(w.root + os.sep))
        self.assertTrue(env["TELEGRAM_STATE_DIR"].startswith(w.root + os.sep))
        self.assertTrue(env["ZUUBA_LAUNCH_AGENTS_DIR"].startswith(w.root + os.sep))
        # A Python's certificate installer is only ever looked for in the test's own folder.
        self.assertTrue(env["ZUUBA_APPLICATIONS_DIR"].startswith(w.root + os.sep))
        for tool in ("claude", "gh", "brew", "bun", "launchctl", "caffeinate", "zuuba"):
            found = shutil.which(tool, path=env["PATH"])
            self.assertTrue(found is None or found.startswith(a.bin + os.sep), "%s is the real one: %s" % (tool, found))
        # The job runner and the keep-awake program, by their real names, refuse to run at all.
        self.assertEqual(subprocess.run(["launchctl", "list"], env=env, capture_output=True).returncode, 97)
        # What the drivers call the user's own folders all resolve inside the temporary home.
        for driver, function, args in (("claude-code", "channel", ["telegram"]),):
            self.assertTrue(call(a, driver, function, *args, TELEGRAM_STATE_DIR=None)["state_dir"].startswith(env["HOME"]))

    def test_the_whole_engines_test_machines_get_a_home_of_their_own_too(self):
        box = k.sandbox(self)
        self.assertTrue(box.env["HOME"].startswith(box.dir + os.sep))
        self.assertEqual(box.env["ZUUBA_NO_UPDATE"], "1")
        self.assertNotIn("CLAUDE_CONFIG_DIR", box.env)


if __name__ == "__main__":
    unittest.main()
