"""testkit: what the engine's tests share.

The AI tool and the code host's tool are stand-ins that answer from files and
log their calls, so no test starts a real session or touches a real host. A
"machine" is a clone of a bare origin with its own stand-ins and its own state
folder; ZUUBA_TEST_NOW moves the clock.
"""

import copy
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile

ENGINE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(ENGINE)
ZUUBA = os.path.join(ENGINE, "zuuba.py")

# Named sessions: the session id is "sess-<name>", the short id never changes.
STUB_AI_NAMED = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "calls.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
with open(os.path.join(d, "argv0.log"), "a") as f:
    f.write(sys.argv[0] + "\n")
agents = os.path.join(d, "agents.json")
if args[:2] == ["agents", "--json"]:
    print(open(agents).read())
    sys.exit(0)
if args[:1] == ["stop"]:
    sys.exit(0)
if "--bg" in args:
    name = args[args.index("--name") + 1]
    rows = json.load(open(agents))
    sid = args[args.index("--resume") + 1] if "--resume" in args else "sess-" + name
    sid = os.environ.get("STUB_SID") or sid
    if not os.environ.get("STUB_UNLISTED"):
        rows.append({"name": name, "sessionId": sid, "status": "working", "pid": 4242, "kind": "background", "cwd": os.getcwd()})
    json.dump(rows, open(agents, "w"))
    print("backgrounded · abcd1234 · " + name)
    sys.exit(0)
sys.exit(3)
'''

# Numbered sessions, and a `stop` that can be made to misbehave the ways the
# real one does.
STUB_AI_NUMBERED = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "calls.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
agents = os.path.join(d, "agents.json")
rows = json.load(open(agents))
if args[:2] == ["agents", "--json"]:
    print(json.dumps(rows))
    # A stopped session that lingers leaves the list after its "linger" listings.
    for r in rows:
        if "linger" in r:
            r["linger"] -= 1
    json.dump([r for r in rows if r.get("linger", 1) > 0], open(agents, "w")); sys.exit(0)
if args[:1] == ["stop"]:
    # STUB_STOP_NAME_FAILS: stopping by name errors, as it can for real; the short id still works.
    if os.environ.get("STUB_STOP_NAME_FAILS") and any(args[1] == r.get("name") for r in rows):
        print("no session " + args[1], file=sys.stderr); sys.exit(1)
    # STUB_STOP_TRANSIENT=N: the first N stops fail as the tool does while its background service restarts.
    n_stops = sum(1 for l in open(os.path.join(d, "calls.log")) if l.startswith('["stop"'))
    if n_stops <= int(os.environ.get("STUB_STOP_TRANSIENT") or 0):
        print("couldn't confirm %s was stopped - try again in a moment" % args[1], file=sys.stderr); sys.exit(1)
    # STUB_STOP_RUNS_WATCH=<zuuba.py>: a background watch fires mid-restart; record what it did.
    if os.environ.get("STUB_STOP_RUNS_WATCH"):
        import subprocess
        w = subprocess.run([sys.executable, os.environ["STUB_STOP_RUNS_WATCH"], "watch"], capture_output=True, text=True)
        open(os.path.join(d, "watch-mid-restart.json"), "w").write(w.stdout)
    hit = lambda r: args[1] in (r.get("sessionId"), r.get("name"), r.get("id"))
    if os.environ.get("STUB_STOP_KILLS_THEN_FAILS"):   # the kill lands, but stop still exits 1
        json.dump([r for r in rows if not hit(r)], open(agents, "w")); sys.exit(1)
    if os.environ.get("STUB_STOP_LINGER"):   # stop returns at once; the session goes a few listings later
        for r in rows:
            if hit(r):
                r["linger"] = int(os.environ["STUB_STOP_LINGER"])
        json.dump(rows, open(agents, "w")); sys.exit(0)
    json.dump([r for r in rows if not hit(r)], open(agents, "w")); sys.exit(0)
if "-p" in args:
    # One printed turn (a probe). The file "probe" says how it goes: absent, it answers;
    # "quota [epoch]", refused as limited (resetting then); anything else, it fails another way.
    how = open(os.path.join(d, "probe")).read().split() if os.path.exists(os.path.join(d, "probe")) else []
    if not how:
        print(json.dumps({"type": "result", "is_error": False, "result": "OK"})); sys.exit(0)
    if how[0] == "quota":
        said = "You've hit your limit" + ("|" + how[1] if len(how) > 1 else "")
        print(json.dumps({"type": "result", "is_error": True, "result": said})); sys.exit(1)
    print("could not reach the service", file=sys.stderr); sys.exit(1)
if "--bg" in args and os.environ.get("STUB_BG_FAIL") and "/zuuba run" in args:
    print("boom", file=sys.stderr); sys.exit(1)
if "--bg" in args:
    name = args[args.index("--name") + 1]
    # Each session started gets its own short id: abcd0001, abcd0002, ...
    sid = "abcd%04d" % sum(1 for l in open(os.path.join(d, "calls.log")) if '"--bg"' in l)
    rows.append({"name": name, "id": sid, "sessionId": sid + "-sess-" + name, "status": "working", "pid": 4242, "kind": "background"})
    json.dump(rows, open(agents, "w"))
    print("backgrounded · " + sid + " · " + name); sys.exit(0)
sys.exit(3)
'''

# The code host's tool. A change is the file pr-<n>.json in the stand-in's
# folder, written the way `pr view --json` prints it; its "files" (path,
# additions, deletions) also answer the listing of files, and its reviews are
# pr-<n>-reviews.json, which recording a review adds to. merged-<branch>.json
# answers `pr list --head`, commit-<sha>.json the changes that hold a commit.
# Every call is logged in gh.log. STUB_GH_DOWN: the code host is out of reach.
STUB_GH = r'''#!/usr/bin/env python3
import json, os, re, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "gh.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
if os.environ.get("STUB_GH_DOWN"):
    print("error connecting to the code host", file=sys.stderr); sys.exit(1)

def load(name, default=None):
    try:
        with open(os.path.join(d, name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default

def flag(name, default=None):
    return args[args.index(name) + 1] if name in args else default

if args[:2] == ["pr", "view"]:
    ref = "current" if args[2] == "--json" else args[2]
    m = re.search(r"/pull/(\d+)", ref)
    change = load("pr-%s.json" % (m.group(1) if m else ref))
    if change is None:
        print("no such PR", file=sys.stderr); sys.exit(1)
    print(json.dumps(change)); sys.exit(0)
if args[:2] == ["pr", "list"]:
    print(json.dumps(load("merged-%s.json" % flag("--head", "").replace("/", "_"), []))); sys.exit(0)
if args[:1] == ["api"]:
    path = next(a for a in args[1:] if a.startswith("repos/")).split("?")[0]
    fields = dict(a.split("=", 1) for a, prev in zip(args[1:], args) if prev == "-f")
    m = re.match(r"repos/[^/]+/[^/]+/pulls/(\d+)/(files|reviews)$", path)
    if m and m.group(2) == "files":
        change = load("pr-%s.json" % m.group(1))
        if change is None:
            print("Not Found", file=sys.stderr); sys.exit(1)
        rows = [{"filename": f["path"], "additions": f.get("additions", 0), "deletions": f.get("deletions", 0)}
                for f in change.get("files") or []]
        # Two pages, the way a long listing arrives: one JSON array after another.
        print(json.dumps(rows[:2]) + json.dumps(rows[2:]) if len(rows) > 2 else json.dumps(rows)); sys.exit(0)
    if m:
        name = "pr-%s-reviews.json" % m.group(1)
        rows = load(name, [])
        if flag("--method") == "POST":
            rows.append({"id": len(rows) + 1, "user": {"login": "the-author"}, "body": fields.get("body", ""),
                         "state": "COMMENTED", "commit_id": fields.get("commit_id"),
                         "author_association": os.environ.get("STUB_GH_ASSOCIATION", "OWNER"),
                         "submitted_at": "2026-11-26T10:00:00Z"})
            with open(os.path.join(d, name), "w") as f:
                json.dump(rows, f)
            print(json.dumps(rows[-1])); sys.exit(0)
        print(json.dumps(rows)); sys.exit(0)
    m = re.match(r"repos/[^/]+/[^/]+/commits/([0-9a-f]+)/pulls$", path)
    if m:
        rows = load("commit-%s.json" % m.group(1))
        if rows is None:
            print("No commit found for SHA", file=sys.stderr); sys.exit(1)
        print(json.dumps(rows)); sys.exit(0)
sys.exit(3)
'''

MACHINES = ("maca", "macb", "macc", "desk-1", "desk-2")

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
}


def base_env():
    env = dict(os.environ, **GIT_ENV)
    for key in list(env):
        if key.startswith("ZUUBA_") or key.startswith("STUB_") or key == "TELEGRAM_STATE_DIR":
            del env[key]
    return env


def git(cwd, *args):
    p = subprocess.run(["git"] + list(args), cwd=cwd, env=base_env(), capture_output=True, text=True)
    assert p.returncode == 0, "git %s: %s" % (" ".join(args), p.stderr)
    return p.stdout.strip()


def profile(**changes):
    """A whole profile for a project called demo, with `changes` applied by
    dotted name ({"budget.ai.day": 50})."""
    with open(os.path.join(ROOT, "profile", "example.json")) as fh:
        p = json.load(fh)
    p.pop("$schema")
    p["project"] = {"name": "Demo", "slug": "demo"}
    p["machines"]["in_charge"] = "maca"
    p["machines"]["list"] = [{"name": n, "type": "macos", "max_workers": 3, "max_worktrees": 99,
                              "min_free_memory_percent": 15, "check_slots": 2, "lanes": []} for n in MACHINES]
    p["ai_tool"].pop("also_install", None)
    p["ai_tool"].pop("fallback", None)
    p["ai_tool"].pop("cooldown_minutes", None)
    p["ai_tool"].pop("stages", None)
    p["budget"]["ai"].pop("by_driver", None)
    for opt in ("build_small", "build_hard", "fix"):   # tests that want them add them
        p["ai_tool"]["jobs"].pop(opt)
    merge = p["code_home"]["merge"]
    merge.pop("prepare_command")
    # A stand-in guard: red while migration 700 is in the tree (or when the
    # test says the main branch itself is red), green otherwise.
    merge["guards"] = [{"name": "migrations", "paths": ["db/migrations/"],
                        "command": "%s scripts/check_migrations.py" % sys.executable}]
    return change(p, changes)


def change(p, changes):
    p = copy.deepcopy(p)
    for dotted, value in changes.items():
        node = p
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node[int(part)] if isinstance(node, list) else node[part]
        if isinstance(node, list):
            node[int(parts[-1])] = value
        elif value is None:
            node.pop(parts[-1], None)
        else:
            node[parts[-1]] = value
    return p


def write_profile(repo, p):
    os.makedirs(os.path.join(repo, ".zuuba"), exist_ok=True)
    with open(os.path.join(repo, ".zuuba", "profile.json"), "w") as fh:
        json.dump(p, fh, indent=2)


def write_stub(path, text):
    with open(path, "w") as fh:
        fh.write(text)
    os.chmod(path, 0o755)


def tmp(case, prefix):
    d = tempfile.TemporaryDirectory(prefix=prefix)
    case.addCleanup(d.cleanup)
    return os.path.realpath(d.name)


class Result:
    def __init__(self, p):
        self.status, self.stdout, self.stderr = p.returncode, p.stdout, p.stderr
        try:
            self.json = json.loads(p.stdout)
        except ValueError:
            self.json = None  # the assertion shows stdout

    def __repr__(self):
        return "exit %s\n%s\n%s" % (self.status, self.stdout, self.stderr)


class Box:
    """One machine: a checkout, stand-ins on PATH, a state folder, and a home
    folder of its own, so that nothing a test starts can read or write the
    real one."""

    def __init__(self, dir, repo, name, stub=STUB_AI_NAMED, sessions=()):
        self.dir, self.repo, self.name = dir, repo, name
        self.home = os.path.join(dir, "home")
        self.user_home = os.path.join(dir, "user-home")
        os.makedirs(self.user_home, exist_ok=True)
        self.bin = os.path.join(dir, "bin")
        os.makedirs(self.bin, exist_ok=True)
        write_stub(os.path.join(self.bin, "claude"), stub)
        write_stub(os.path.join(self.bin, "gh"), STUB_GH)
        self.set_sessions(list(sessions))
        open(os.path.join(dir, "calls.log"), "w").close()
        self.env = dict(
            base_env(), PATH="%s:%s" % (self.bin, os.environ["PATH"]), STUB_DIR=dir,
            ZUUBA_HOME=self.home, ZUUBA_CLAUDE=os.path.join(self.bin, "claude"),
            ZUUBA_TEST_FREE_MEM="50", ZUUBA_TRANSCRIPTS=os.path.join(dir, "transcripts"),
            ZUUBA_CHECK_SLOT_DIR=os.path.join(dir, "slots"), ZUUBA_SID_TRIES="2",
            TELEGRAM_STATE_DIR=os.path.join(dir, "telegram"), ZUUBA_NO_NOTIFY="1",
            ZUUBA_LAUNCH_AGENTS_DIR=os.path.join(dir, "LaunchAgents"), ZUUBA_NO_LAUNCHCTL="1",
            ZUUBA_APPLICATIONS_DIR=os.path.join(dir, "Applications"),
            ZUUBA_NO_KEEP_AWAKE="1", ZUUBA_NO_UPDATE="1", HOME=self.user_home,
            # The owner is away unless a test says otherwise: never the real keyboard.
            ZUUBA_TEST_IDLE_S="3600")
        # The AI tool's own setting for where its settings are would lead out of that home again.
        self.env.pop("CLAUDE_CONFIG_DIR", None)

    def is_machine(self, name=None):
        """Write the machine file by hand, as `install` would."""
        os.makedirs(self.home, exist_ok=True)
        with open(os.path.join(self.home, "machine.json"), "w") as fh:
            json.dump({"machine_version": 1, "project": "demo", "name": name or self.name, "checkout": self.repo}, fh)
        return self

    def run(self, *args, **extra):
        env = dict(self.env, **{k: v for k, v in extra.items() if v is not None})
        for k, v in extra.items():
            if v is None:
                env.pop(k, None)
        return Result(subprocess.run([sys.executable, ZUUBA] + list(args), cwd=self.repo, env=env,
                                     capture_output=True, text=True))

    def at(self, iso, *args):
        return self.run(*(args or ("watch",)), ZUUBA_TEST_NOW=iso)

    # --- the stand-in AI tool ---

    def set_sessions(self, rows):
        with open(os.path.join(self.dir, "agents.json"), "w") as fh:
            json.dump(rows, fh)

    def sessions(self):
        with open(os.path.join(self.dir, "agents.json")) as fh:
            return json.load(fh)

    def names(self):
        return sorted(r["name"] for r in self.sessions())

    def calls(self):
        with open(os.path.join(self.dir, "calls.log")) as fh:
            return [json.loads(line) for line in fh if line.strip()]

    def bg_calls(self):
        return [c for c in self.calls() if "--bg" in c]

    def stops(self):
        return [c for c in self.calls() if c[0] == "stop"]

    def started(self, name):
        return any("--bg" in c and c[c.index("--name") + 1] == name for c in self.calls())

    def transcript(self, sid, rows):
        d = os.path.join(self.env["ZUUBA_TRANSCRIPTS"], "proj")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, sid + ".jsonl"), "w") as fh:
            fh.write("\n".join(json.dumps(r) for r in rows) + "\n")

    def state(self, name="state.json"):
        with open(os.path.join(self.home, name)) as fh:
            return json.load(fh)

    def brief(self):
        path = os.path.join(self.dir, "brief.md")
        with open(path, "w") as fh:
            fh.write("do the thing\n")
        return path


def session(name, **extra):
    """A row as the AI tool lists it."""
    return dict({"name": name, "sessionId": "sess-" + name, "status": "working", "pid": 1, "kind": "background"}, **extra)


def sandbox(case, sessions=(), **changes):
    """One machine (maca) with a checkout that has no origin: the profile in
    force is the checkout's own copy, so a test changes it by rewriting it."""
    d = tmp(case, "zuuba-")
    repo = os.path.join(d, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    write_profile(repo, profile(**changes))
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    box = Box(d, repo, "maca", sessions=sessions).is_machine()
    box.set = lambda **more: write_profile(repo, profile(**dict(changes, **more)))
    return box


class World:
    """A bare origin holding a project, and machines cloned from it."""

    def __init__(self, case, **changes):
        self.case = case
        self.root = tmp(case, "zuuba-world-")
        self.origin = os.path.join(self.root, "origin.git")
        self.seed = os.path.join(self.root, "seed")
        git(self.root, "init", "-q", "--bare", self.origin)
        git(self.origin, "symbolic-ref", "HEAD", "refs/heads/main")
        os.makedirs(self.seed)
        git(self.seed, "init", "-q")
        git(self.seed, "symbolic-ref", "HEAD", "refs/heads/main")
        write_profile(self.seed, profile(**changes))
        with open(os.path.join(self.seed, "a.txt"), "w") as fh:
            fh.write("one\n")
        git(self.seed, "add", ".")
        git(self.seed, "commit", "-q", "-m", "base")
        git(self.seed, "remote", "add", "origin", self.origin)
        git(self.seed, "push", "-q", "origin", "main")

    def machine(self, name, sessions=(), stub=STUB_AI_NUMBERED, install=True):
        d = os.path.join(self.root, name)
        os.makedirs(d)
        git(d, "clone", "-q", self.origin, os.path.join(d, "repo"))
        box = Box(d, os.path.join(d, "repo"), name, stub=stub, sessions=sessions)
        if install:
            r = box.run("install", "--name", name)
            assert r.status == 0, r
        return box

    def ref(self, name):
        p = subprocess.run(["git", "--git-dir", self.origin, "log", "-1", "--format=%B", name],
                           capture_output=True, text=True)
        return json.loads(p.stdout) if p.returncode == 0 else None

    def lease(self):
        return self.ref("refs/zuuba/lease")

    def push_profile(self, **changes):
        """Land a change to the profile on the main branch, as a merged pull request would."""
        git(self.seed, "pull", "-q", "origin", "main")
        with open(os.path.join(self.seed, ".zuuba", "profile.json")) as fh:
            p = json.load(fh)
        write_profile(self.seed, change(p, changes))
        git(self.seed, "commit", "-q", "-am", "profile")
        git(self.seed, "push", "-q", "origin", "main")


T0 = "2026-11-26T10:00:00+00:00"


def plus(minutes):
    return (dt.datetime.fromisoformat(T0) + dt.timedelta(minutes=minutes)).isoformat()


def stamp(when):
    return dt.datetime.fromisoformat(when).timestamp()
