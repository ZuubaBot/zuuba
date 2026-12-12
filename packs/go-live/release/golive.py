"""golive: what the go-live pack's tools share.

Standard library only, and it runs on Python 3.9, like the engine. A project
copies this file with the tools that import it (packs/go-live/release/README.md).

What is here, and the rule each part keeps:

  Outside      every command that reaches a cloud, a store or the code host
               goes through one object. A command that changes something is
               marked as one, so a run with --dry-run cannot send it.
  RunState     a run writes down that it started, and how it ended. A log that
               stops is not a run that finished; this file is how the two are
               told apart afterwards.
  load_config  the pack's one configuration file: everything that is the
               project's own. A setting the format does not know is an error.
  load_access  where a machine keeps the access the tools need. Never the
               profile, never the configuration file, never printed.
"""

import datetime as dt
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import tarfile

CONFIG = ".zuuba/go-live.json"
VERSION = 1

OK, FAILED, USAGE, REFUSED = 0, 1, 2, 3


class Refusal(Exception):
    """The tool will not do this, and nothing was changed."""


class Failure(Exception):
    """It went wrong after changes began, or the answer could not be had."""


def say(text):
    """Progress, for whoever watches. The answer itself goes to stdout."""
    sys.stderr.write(text.rstrip("\n") + "\n")
    sys.stderr.flush()


def answer(text):
    sys.stdout.write(text.rstrip("\n") + "\n")
    sys.stdout.flush()


# --- commands that leave this machine ---------------------------------------

class Outside:
    """Runs the outside tools. `read` always runs: a dry run must look at the
    real state to say truthfully what it would do. `change` runs only when the
    run is not a dry one."""

    def __init__(self, dry=False):
        self.dry = dry
        self.env = dict(os.environ, AWS_PAGER="", NO_COLOR="1")

    def read(self, argv, cwd=None, stdin=None, env=None):
        try:
            return subprocess.run(argv, cwd=cwd, input=stdin, env=env or self.env, capture_output=True, text=True)
        except FileNotFoundError:
            raise Failure("%s is not installed on this machine" % argv[0])

    def read_json(self, argv, cwd=None, why="could not ask"):
        """A read that must answer in JSON. Anything else is 'could not tell',
        never an empty answer taken for 'nothing there'."""
        p = self.read(argv, cwd=cwd)
        if p.returncode != 0:
            raise Failure("%s: %s exited %d: %s" % (why, " ".join(argv[:3]), p.returncode, last_lines(p.stderr)))
        try:
            return json.loads(p.stdout) if p.stdout.strip() else {}
        except ValueError:
            raise Failure("%s: %s did not answer in JSON" % (why, " ".join(argv[:3])))

    def change(self, what, argv, cwd=None, env=None, show=True):
        """Run a command that changes something. In a dry run, say what it
        would do and return None."""
        if self.dry:
            say("would: %s" % what)
            return None
        say("now: %s" % what)
        try:
            p = subprocess.run(argv, cwd=cwd, env=env or self.env, stdout=subprocess.PIPE,
                               stderr=None if show else subprocess.PIPE, text=True)
        except FileNotFoundError:
            raise Failure("%s is not installed on this machine" % argv[0])
        if p.returncode != 0:
            raise Failure("%s: %s exited %d%s" % (what, " ".join(argv[:3]), p.returncode,
                                                 "" if show else ": " + last_lines(p.stderr)))
        return p


def last_lines(text, n=4):
    lines = [line for line in (text or "").strip().splitlines() if line.strip()]
    return " | ".join(lines[-n:]) if lines else "(it printed nothing)"


def poll_seconds(default):
    """How long to sleep between two looks. The override is for tests."""
    raw = os.environ.get("ZUUBA_GOLIVE_POLL_SECONDS", "")
    try:
        return float(raw) if raw else default
    except ValueError:
        return default


# --- the run state ----------------------------------------------------------

class RunState:
    """One file, rewritten whole, with exactly one `state=` line.

    `running` with a process that is gone means the run was killed and nothing
    after that point happened. The file is rewritten and never added to: an
    added line would leave `running` above `exited` in every finished run."""

    def __init__(self, path, what):
        self.path, self.what, self.signal = path, what, None
        self.started = now()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._write("running", [])
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, self._caught)

    def _caught(self, signum, _frame):
        self.signal = signal.Signals(signum).name
        raise SystemExit(128 + signum)

    def _write(self, state, more):
        lines = ["state=%s" % state, "pid=%d" % os.getpid(), "what=%s" % self.what, "started=%s" % self.started] + more
        tmp = "%s.%d.tmp" % (self.path, os.getpid())
        with open(tmp, "w") as fh:
            fh.write("\n".join(lines) + "\n")
        os.replace(tmp, self.path)

    def close(self, code):
        if self.signal:
            self._write("killed", ["signal=%s" % self.signal, "code=%s" % code, "finished=%s" % now()])
        else:
            self._write("exited", ["code=%s" % code, "finished=%s" % now()])


def read_state(path):
    """What a run file says, with the one judgement a reader must not skip:
    whether the process it names is still there."""
    try:
        with open(path) as fh:
            fields = dict(line.rstrip("\n").split("=", 1) for line in fh if "=" in line)
    except OSError:
        return {"state": "none"}
    if fields.get("state") == "running":
        try:
            os.kill(int(fields.get("pid", "0")), 0)
        except (OSError, ValueError):
            fields["state"] = "died"   # killed too hard to write anything down
    return fields


def recorded(path, what, body):
    """Run `body` with its start and its end written down."""
    state = RunState(path, what)
    code = FAILED
    try:
        code = body()
        return code
    except SystemExit as stop:
        code = stop.code if isinstance(stop.code, int) else FAILED
        raise
    finally:
        state.close(code)


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def only_one(path):
    """Hold a lock for as long as this process lives. Refuse when another
    process on this machine holds it."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fh = open(path, "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        raise Refusal("another run of this tool is under way on this machine (%s is held)" % path)
    return fh


# --- the configuration file -------------------------------------------------

def _is(kind):
    return lambda v: isinstance(v, kind) and not isinstance(v, bool)


TEXT = lambda v: isinstance(v, str) and v != ""   # noqa: E731
TEXTS = lambda v: isinstance(v, list) and all(TEXT(x) for x in v)   # noqa: E731
TEXT_MAP = lambda v: isinstance(v, dict) and all(TEXT(k) and isinstance(x, str) for k, x in v.items())   # noqa: E731
NUMBER = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0   # noqa: E731
OBJECT = _is(dict)
FLAG = lambda v: isinstance(v, bool)   # noqa: E731


def check_keys(node, where, required, optional, errors):
    """Every required setting is there and well formed, and nothing is there
    that the format does not know: a misspelt setting silently ignored would
    leave a default in force with nobody the wiser."""
    if not isinstance(node, dict):
        errors.append("%s must be an object" % where)
        return False
    for key in node:
        if key not in required and key not in optional:
            errors.append("%s.%s is not a setting this pack knows" % (where, key))
    for key, good in required.items():
        if key not in node:
            errors.append("%s.%s is missing" % (where, key))
        elif not good(node[key]):
            errors.append("%s.%s is not the kind of value it must be" % (where, key))
    for key, good in optional.items():
        if key in node and not good(node[key]):
            errors.append("%s.%s is not the kind of value it must be" % (where, key))
    return True


def find_repo(start=None):
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=start or os.getcwd(), capture_output=True, text=True)
    if p.returncode != 0:
        raise Refusal("run this from inside the project's checkout")
    return p.stdout.strip()


def load_config(repo, path=None, text=None):
    """The pack's configuration, from a file or from text already read (the
    tools read it from the commit being released, not from the working tree)."""
    where = path or (os.path.join(repo, CONFIG) if repo else CONFIG)
    try:
        if text is None:
            with open(where) as fh:
                text = fh.read()
        cfg = json.loads(text)
    except OSError:
        raise Refusal("no pack configuration at %s" % where)
    except ValueError as err:
        raise Refusal("%s is not valid JSON: %s" % (where, err))
    errors = []
    check_keys(cfg, "go-live", {
        "go_live_version": lambda v: v == VERSION,
        "project": lambda v: isinstance(v, str) and bool(re.match(r"^[a-z0-9][a-z0-9-]{0,39}$", v)),
    }, {"$comment": TEXT, "release": OBJECT, "mobile": OBJECT}, errors)
    if errors:
        raise Refusal("the pack configuration is not usable: " + "; ".join(errors))
    return cfg


def state_dir(cfg):
    """Where this machine keeps the pack's run files for the project."""
    return os.environ.get("ZUUBA_GOLIVE_STATE") or os.path.join(
        os.path.expanduser("~"), ".zuuba", cfg["project"], "go-live")


def load_access(cfg):
    """Read the machine's access file into this process's environment.

    It holds names and where key files are, one NAME=value a line. It is read
    only by its owner: a file others can read is refused, not used. A value is
    never printed, and a name already set in the environment wins."""
    path = os.environ.get("ZUUBA_GOLIVE_ACCESS") or os.path.join(
        os.path.expanduser("~"), ".zuuba", cfg["project"], "go-live.env")
    if not os.path.isfile(path):
        return []
    if os.stat(path).st_mode & 0o077:
        raise Refusal("%s can be read by other users of this machine: make it readable by its owner only" % path)
    names = []
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            name = name.strip()
            if re.match(r"^[A-Z][A-Z0-9_]*$", name):
                names.append(name)
                os.environ.setdefault(name, value.strip().strip('"').strip("'"))
    return names


# --- git --------------------------------------------------------------------

COMMIT_ID = re.compile(r"^[0-9a-f]{7,40}$")


def git(repo, *args, check=True):
    p = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True)
    if check and p.returncode != 0:
        raise Failure("git %s: %s" % (" ".join(args[:2]), last_lines(p.stderr)))
    return p


def commit_of(repo, value, what):
    """A commit id as its full form. A branch or a tag is refused: a name
    moves, and the commit that was checked is the only one to act on."""
    if not COMMIT_ID.match(value or ""):
        raise Refusal("%s takes a commit id (7 to 40 hex characters), not %r" % (what, value))
    p = git(repo, "rev-parse", "--verify", "-q", value + "^{commit}", check=False)
    if p.returncode != 0:
        raise Refusal("%s %s is not a commit this checkout has" % (what, value))
    return p.stdout.strip()


def is_ancestor(repo, older, newer):
    return git(repo, "merge-base", "--is-ancestor", older, newer, check=False).returncode == 0


def changed(repo, a, b):
    """The paths that differ between two commits.

    Two dots, not three: the question is whether what runs differs from what
    is to be released, in either direction, and an undo runs it backwards.
    No rename detection: a file moved out of a part must still count as a
    change to that part. NUL-separated: git quotes any path that is not plain
    ASCII otherwise, and a quoted path matches no pattern."""
    out = git(repo, "diff", "--no-renames", "-z", "--name-only", a, b).stdout
    return [path for path in out.split("\0") if path]


def show(repo, commit, path):
    """A file as one commit has it, or None."""
    p = git(repo, "show", "%s:%s" % (commit, path), check=False)
    return p.stdout if p.returncode == 0 else None


def export(repo, commit, dest):
    """The files of exactly one commit, in a folder of their own. Everything
    that is built is built from here, never from a working tree: a working
    tree can have any branch open and edits that were never committed."""
    os.makedirs(dest, exist_ok=True)
    p = subprocess.Popen(["git", "-C", repo, "archive", "--format=tar", commit], stdout=subprocess.PIPE)
    # Newer Pythons refuse, on request, an archive member that would land outside the folder.
    safe = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
    with tarfile.open(fileobj=p.stdout, mode="r|") as tar:
        tar.extractall(dest, **safe)
    if p.wait() != 0:
        raise Failure("could not export commit %s" % commit[:12])
    return dest


def pattern_re(pattern):
    """A pattern for paths, as the profile writes them: a star stays inside
    one folder name, two stars cross folders, a trailing slash means
    everything under."""
    if pattern.endswith("/"):
        pattern += "**"
    expr, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            expr, i = expr + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            expr, i = expr + ".*", i + 2
        elif pattern[i] == "*":
            expr, i = expr + "[^/]*", i + 1
        elif pattern[i] == "?":
            expr, i = expr + "[^/]", i + 1
        else:
            expr, i = expr + re.escape(pattern[i]), i + 1
    return re.compile(expr + r"\Z")


def matches(path, patterns):
    return any(pattern_re(p).match(path) for p in patterns)


def main(body):
    """Turn a tool's refusals and failures into its last line and its exit
    status: 3 refused and nothing changed, 1 failed or could not tell."""
    try:
        return body()
    except Refusal as why:
        answer("REFUSED, nothing changed: %s" % why)
        return REFUSED
    except Failure as why:
        answer("FAILED: %s" % why)
        return FAILED
