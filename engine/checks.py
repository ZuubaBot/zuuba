"""checks: run the project's checks once for each state of the code.

The profile gives the command for each of three moments (code_home.checks):

  before-review   once on a change, before its first review   (before_review)
  merge           once over a batch, before anything lands    (command)
  release         once over everything in a release           (release)

A moment the profile leaves out runs `command`. Every run holds one place in
the machine's check queue (checkqueue.py).

One run per state of the code. A state is a working tree, the commit it is
on, and everything in it that is not committed: the tracked changes and the
contents of every untracked file. Running the same checks again on the same
state cannot give a new answer, so a repeat is not run: the answer it would
give is the one on record, and that is what comes back. Any edit, committed
or not, is a new state.

Which run covers which: a run covers a later one of the same moment, and one
whose command line is the same. The run before the first review also covers
the merge run, because it is the wider of the two: a clean first review
leaves the tree as that run saw it, and its answer is the merge step's.

A run is recorded only when the command finished and gave its own answer. One
that was killed, or could not start, records nothing, so trying again needs
no leave. --force runs whatever is on record and is itself never recorded: it
is for a run the user asked for by name.

Exit 0: the checks passed (now, or on record). Exit 3: they did not. Exit 1:
there is no answer (the run was killed, or the command could not be started).
"""

import datetime as dt
import fcntl
import hashlib
import os
import shlex
import signal
import subprocess
import sys
import time

import checkqueue
import merge
from base import env_int, fail, out, read_json, sh, write_json
from context import primary_checkout
from review import REFUSED, toplevel

SETTING = {"before-review": "before_review", "merge": "command", "release": "release"}
# A moment whose run also answers for another.
COVERS = {"before-review": ("merge",)}
KEEP_RUNS, KEEP_LOGS, TAIL = 200, 20, 4000
WAIT_MINUTES = 15   # how long a run waits for a place before it runs anyway


def say(text):
    sys.stderr.write("zuuba checks: %s\n" % text)
    sys.stderr.flush()


def state_of(tree):
    """(commit, a hash of everything not committed), or None when git cannot
    say. Contents, not names: a fix to a file already changed is a new state."""
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    head = sh(["git", "-C", tree, "rev-parse", "HEAD"], check=False, env=env)
    if head.returncode != 0:
        return None
    digest = hashlib.sha256()
    for args in (["status", "--porcelain"], ["diff", "HEAD"]):
        p = subprocess.run(["git", "-C", tree] + args, env=env, capture_output=True)
        if p.returncode != 0:
            return None
        digest.update(p.stdout)
    others = subprocess.run(["git", "-C", tree, "ls-files", "--others", "--exclude-standard", "-z"], env=env,
                            capture_output=True)
    if others.returncode != 0:
        return None
    for name in sorted(n for n in others.stdout.split(b"\0") if n):
        digest.update(name + b"\0")
        path = os.path.join(os.fsencode(tree), name)
        try:
            if os.path.islink(path):
                digest.update(os.fsencode(os.readlink(path)))
            else:
                with open(path, "rb") as fh:
                    for block in iter(lambda: fh.read(1 << 20), b""):
                        digest.update(block)
        except OSError:
            digest.update(b"?")
    return head.stdout.strip(), digest.hexdigest()[:16]


def on_record(ctx, tree, state, kind, line):
    """The run on record that already answers for this one, or None."""
    for run in reversed(read_json(ctx.path("checks.json")).get("runs") or []):
        if (run.get("tree"), run.get("commit"), run.get("state")) != (tree, state[0], state[1]):
            continue
        if run.get("kind") == kind or run.get("command") == line or kind in COVERS.get(run.get("kind"), ()):
            return run
    return None


def remember(ctx, run):
    """Best effort: a run that cannot be recorded only means a repeat stays
    possible."""
    try:
        with open(ctx.path("checks.lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            runs = (read_json(ctx.path("checks.json")).get("runs") or []) + [run]
            write_json(ctx.path("checks.json"), {"runs": runs[-KEEP_RUNS:]})
        return True
    except OSError:
        return False


def log_file(ctx, kind):
    folder = ctx.path("checks")
    os.makedirs(folder, exist_ok=True)
    for old in sorted(n for n in os.listdir(folder) if n.endswith(".log"))[:-KEEP_LOGS]:
        try:
            os.unlink(os.path.join(folder, old))
        except OSError:
            pass
    return os.path.join(folder, "%s-%s-%d.log" % (dt.datetime.now().strftime("%Y%m%d-%H%M%S"), kind, os.getpid()))


def run(line, tree, log, place):
    """Run the command with its output going to `log`, and to this run's
    stderr as it is written. Returns the exit status: negative when a signal
    ended it."""
    env = dict(os.environ)
    env[checkqueue.INSIDE] = str(place) if place else "unqueued"
    with open(log, "wb") as sink:
        child = subprocess.Popen(line, shell=True, cwd=tree, env=env, stdin=subprocess.DEVNULL, stdout=sink,
                                 stderr=subprocess.STDOUT)

    # An interrupt reaches the command through the terminal's process group.
    # A stop sent to this run alone is passed on, and this run keeps waiting,
    # so the place stays held until the command has stopped.
    def forward(signum, _frame):
        try:
            child.send_signal(signum)
        except OSError:
            pass
    old = {s: signal.signal(s, forward) for s in (signal.SIGTERM, signal.SIGHUP)}
    old[signal.SIGINT] = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        # The log is read, not a pipe: a process the command leaves behind
        # would keep a pipe open, and this run with it.
        with open(log, "rb") as source:
            while True:
                done = child.poll() is not None
                block = source.read()
                if block:
                    sys.stderr.buffer.write(block)
                    sys.stderr.flush()
                if done:
                    return child.returncode
                time.sleep(0.1)
    finally:
        for s, handler in old.items():
            signal.signal(s, handler)


def tail(log):
    try:
        with open(log, "rb") as fh:
            fh.seek(max(os.path.getsize(log) - TAIL, 0))
            return fh.read().decode("utf-8", "replace").strip()
    except OSError:
        return ""


def cmd_checks(ctx, args):
    kind = args.kind
    tree = toplevel(args.tree or os.getcwd())
    if not tree or primary_checkout(tree) != ctx.checkout:
        fail("run this inside the tree to check, or name it with --tree: the project's checkout or one of its "
             "worktrees", 2)
    checks = ctx.profile["code_home"]["checks"]
    line = merge.command_line(ctx, checks.get(SETTING[kind]) or checks["command"], tree)
    if "{base}" in line:
        # A run over everything since some commit: the caller says which.
        if not args.base:
            fail("this project's %s run measures from a commit: give it with --base (for a release, the commit "
                 "production runs now)" % kind, 2)
        line = line.replace("{base}", shlex.quote(args.base))
    base = {"ok": True, "kind": kind, "tree": tree, "command": line}

    state = state_of(tree)
    if state and not args.force:
        earlier = on_record(ctx, tree, state, kind, line)
        if earlier:
            passed = bool(earlier.get("passed"))
            out(ctx.answer(dict(base, ran=False, repeat=True, passed=passed, commit=state[0], covered_by=earlier["kind"],
                                ran_at=earlier.get("at"), log=earlier.get("log"),
                                why="the %s run already answered for this exact state of the code (same commit, "
                                    "same files), and it %s. Nothing has changed since, so the answer cannot have."
                                    % (earlier["kind"], "passed" if passed else "failed"))))
            if not passed:
                raise SystemExit(REFUSED)
            return

    # No machine file (a runner that is not one of the project's machines): no queue.
    slots = ctx.entry["check_slots"] if ctx.entry else 0
    wait_s = env_int("ZUUBA_CHECK_WAIT_S", (ctx.entry or {}).get("check_wait_minutes", WAIT_MINUTES) * 60)
    label = "pid %d, since %s, %s in %s" % (os.getpid(), time.strftime("%H:%M:%S"), kind, tree)
    try:
        held, queue = checkqueue.take(ctx.check_slot_dir(), slots, label, wait_s, say)
    except KeyboardInterrupt:
        raise SystemExit(130)
    if queue["note"] and slots:
        say(queue["note"])
    log = log_file(ctx, kind)
    started = time.monotonic()
    try:
        status = run(line, tree, log, queue["place"])
    finally:
        if held:
            held.release()
    seconds = round(time.monotonic() - started)
    answer = dict(base, ran=True, repeat=False, forced=bool(args.force), queue=queue, seconds=seconds, log=log,
                  output=tail(log))
    if status < 0 or status in (126, 127) or status > 128:
        # Killed (a shell reports that as 128 plus the signal), or the command
        # itself could not be started: nothing was answered, so nothing is
        # recorded and the next try is free.
        if status in (126, 127):
            why = "the command could not be started (exit %d)" % status
        else:
            why = "a signal ended it (%d)" % (-status if status < 0 else status - 128)
        out(ctx.answer(dict(answer, ok=False, finished=False, recorded=False,
                            error="the checks gave no answer: %s" % why)))
        raise SystemExit(1)
    passed = status == 0
    after = state_of(tree)   # what the run left: that is the state a repeat would find
    recorded = False
    if after and not args.force:
        recorded = remember(ctx, {"tree": tree, "commit": after[0], "state": after[1], "kind": kind, "command": line,
                                  "passed": passed, "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                                  "log": log})
    out(ctx.answer(dict(answer, finished=True, passed=passed, exit_status=status, recorded=recorded,
                        commit=after[0] if after else None)))
    if not passed:
        raise SystemExit(REFUSED)
