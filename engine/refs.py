"""refs: small facts every machine must agree on, kept on the code host.

Each fact is a git ref on origin whose tip is an empty commit with JSON as its
message. A new value is a child of the commit it was read from and is pushed
WITHOUT force, so origin accepts it only if nobody moved the ref in between: a
compare-and-swap. Two machines can never both win.

Nothing here touches a working tree or a branch.

Orders and their results (orders.py), and the owner's replies to another
machine (delegate.py), are written with swap() instead: the new value is a
commit with no parent, and origin takes it only while the ref still holds the
value it was read at. That is a compare-and-swap too, and the ref keeps no
history. What is written there is sealed (seal.py), ciphertext only: a code
host may keep a replaced commit fetchable by its id, and the seal is what
keeps that unreadable.
"""

import json
import os
import subprocess

from base import sh

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
GIT_ID = {"GIT_AUTHOR_NAME": "Zuuba", "GIT_AUTHOR_EMAIL": "zuuba@localhost",
          "GIT_COMMITTER_NAME": "Zuuba", "GIT_COMMITTER_EMAIL": "zuuba@localhost"}

LEASE = "refs/zuuba/lease"
SHARED = "refs/zuuba/shared"
CHECKIN_PREFIX = "refs/zuuba/checkin/"
CHECKIN_SEEN = "refs/zuuba/seen/checkin/"  # local copies, fetched with --prune
INBOX_PREFIX = "refs/zuuba/inbox/"
ORDERS_PREFIX = "refs/zuuba/orders/"     # the manager's orders to one machine
RESULTS_PREFIX = "refs/zuuba/results/"   # that machine's answers, and its waiting sessions
SEEN = "refs/zuuba/seen/"                # local copies of what swap() wrote, as last read


def git_env():
    return dict(os.environ, **GIT_ID)


def _origin(args, timeout, env=None):
    """One git call that goes to origin, given at most `timeout` seconds (None:
    as long as it takes). Raises RuntimeError when it gives no answer in time."""
    try:
        return subprocess.run(args, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError("cannot reach origin: no answer within %d s" % timeout)


def read(root, ref, timeout=None):
    """(sha, dict) from origin, (None, None) when the ref does not exist yet.
    Raises RuntimeError when origin can't be reached (or, given `timeout`,
    does not answer within it): callers must then do nothing, never guess."""
    p = _origin(["git", "-C", root, "ls-remote", "origin", ref], timeout)
    if p.returncode != 0:
        raise RuntimeError("cannot reach origin: " + p.stderr.strip()[:200])
    if not p.stdout.strip():
        return None, None
    sha = p.stdout.split()[0]
    f = _origin(["git", "-C", root, "fetch", "-q", "--no-tags", "origin", ref], timeout)
    if f.returncode != 0:
        raise RuntimeError("cannot read %s from origin: %s" % (ref, f.stderr.strip()[:200]))
    msg = sh(["git", "-C", root, "log", "-1", "--format=%B", sha]).stdout.strip()
    try:
        data = json.loads(msg)
    except ValueError:
        data = {}
    return sha, data if isinstance(data, dict) else {}


def write(root, ref, parent, data):
    """Compare-and-swap: True when origin took it, False when origin says the
    ref moved. Raises Unconfirmed when the push failed and origin could not
    then be asked: a write that may have won is never called lost."""
    env = git_env()
    args = ["git", "-C", root, "commit-tree", EMPTY_TREE, "-m", json.dumps(data, sort_keys=True)]
    if parent:
        args[4:4] = ["-p", parent]
    sha = sh(args, env=env).stdout.strip()
    p = sh(["git", "-C", root, "push", "-q", "origin", "%s:%s" % (sha, ref)], check=False, env=env)
    if p.returncode == 0:
        return True
    # A push can land and still exit non-zero (the connection drops after origin
    # took the ref). Ask origin what the ref holds before calling the write lost:
    # a machine that won reporting it lost stands down with nobody in charge.
    held = holds(root, ref, sha)
    if held is None:
        raise Unconfirmed("the push failed and origin could not be asked whether it landed: " + p.stderr.strip()[:200])
    return held


def holds(root, ref, sha, timeout=None):
    """Does origin's `ref` hold `sha`? None when origin gave no answer, or the
    look could not start."""
    try:
        q = _origin(["git", "-C", root, "ls-remote", "origin", ref], timeout)
    except (RuntimeError, OSError):
        return None
    if q.returncode != 0:
        return None
    return q.stdout.split()[:1] == [sha]


def landed(root, ref, sha, timeout=None):
    return holds(root, ref, sha, timeout) is True


def fetch_checkins(root, timeout=None):
    """Every check-in on origin, as dicts with "sha" and "ref" added. Raises
    RuntimeError when origin can't be reached (or within `timeout`)."""
    p = _origin(["git", "-C", root, "fetch", "-q", "--no-tags", "--prune", "origin",
                 "+%s*:%s*" % (CHECKIN_PREFIX, CHECKIN_SEEN)], timeout)
    if p.returncode != 0:
        raise RuntimeError("cannot reach origin: " + p.stderr.strip()[:200])
    listing = sh(["git", "-C", root, "for-each-ref", "--format=%(refname) %(objectname) %(contents:subject)",
                  CHECKIN_SEEN]).stdout
    rows = []
    for line in listing.splitlines():
        ref, sha, msg = (line.split(" ", 2) + ["", ""])[:3]
        try:
            row = json.loads(msg)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("host"):
            rows.append(dict(row, sha=sha, ref=ref[len(CHECKIN_SEEN):]))
    return rows


def check_in(root, name, data, rows=None):
    """Best effort: True when origin took this machine's check-in. `rows`:
    the check-ins just fetched, when the caller has them."""
    if rows is None:
        try:
            rows = fetch_checkins(root)
        except RuntimeError:
            return False
    parent = next((r["sha"] for r in rows if r["ref"] == name), None)
    env = git_env()
    args = ["git", "-C", root, "commit-tree", EMPTY_TREE, "-m", json.dumps(data, sort_keys=True)]
    sha = sh(args + (["-p", parent] if parent else []), env=env).stdout.strip()
    p = sh(["git", "-C", root, "push", "-q", "origin", "%s:%s%s" % (sha, CHECKIN_PREFIX, name)], check=False, env=env)
    return p.returncode == 0


# --- refs that keep no history: orders, results and owner replies ---------------------

PEEK_TIMEOUT_S = 20     # the longest one look at a ref may take
NET_TIMEOUT_S = 60      # the longest any other call to origin for orders may take


class Unconfirmed(RuntimeError):
    """A push that may have landed: it gave no answer in time, or failed, and
    origin could not then be asked what the ref holds."""


def peek(root, ref, timeout=None):
    """The commit origin holds for `ref`, None when it does not exist: one
    cheap call, nothing fetched, never longer than `timeout` (PEEK_TIMEOUT_S
    when not given). Raises RuntimeError when origin can't be reached in that time."""
    p = _origin(["git", "-C", root, "ls-remote", "origin", ref], timeout or PEEK_TIMEOUT_S)
    if p.returncode != 0:
        raise RuntimeError("cannot reach origin: " + p.stderr.strip()[:200])
    return p.stdout.split()[0] if p.stdout.strip() else None


def read_swapped(root, ref, timeout=None):
    """(sha, dict) for a ref written by swap(), (None, None) when it does not
    exist yet. The ref is fetched into a local copy and read from there, so the
    sha and the value always belong together even if the ref moves between the
    two calls (its old value has no child to bring it along). Each call to
    origin gets at most `timeout` seconds (NET_TIMEOUT_S when not given).
    Raises RuntimeError when origin can't be reached in that time."""
    timeout = timeout or NET_TIMEOUT_S
    if peek(root, ref, min(timeout, PEEK_TIMEOUT_S)) is None:
        return None, None
    local = SEEN + ref[len("refs/zuuba/"):]
    p = _origin(["git", "-C", root, "fetch", "-q", "--no-tags", "origin", "+%s:%s" % (ref, local)], timeout)
    if p.returncode != 0:
        raise RuntimeError("cannot read %s from origin: %s" % (ref, p.stderr.strip()[:200]))
    sha = sh(["git", "-C", root, "rev-parse", local]).stdout.strip()
    msg = sh(["git", "-C", root, "log", "-1", "--format=%B", sha]).stdout.strip()
    try:
        data = json.loads(msg)
    except ValueError:
        data = {}
    return sha, data if isinstance(data, dict) else {}


def swap(root, ref, expected, data, timeout=None):
    """Compare-and-swap that keeps no history: True when origin took `data`,
    False when the ref no longer holds `expected` (None: when it has come to
    exist). The value goes to git on standard input, so its size is never
    limited by the length of a command line. The push gets at most `timeout`
    seconds (NET_TIMEOUT_S when not given). False only when origin says the
    ref holds something else; Unconfirmed when the push may still land (it
    gave no answer, or origin could not be asked after it failed)."""
    return push_value(root, ref, expected, make_value(root, data), timeout)


def make_value(root, data):
    """The commit with no parent that holds `data`, made here: nothing goes to
    origin, so a RuntimeError from it means nothing was sent."""
    made = subprocess.run(["git", "-C", root, "commit-tree", EMPTY_TREE, "-F", "-"], input=json.dumps(data, sort_keys=True),
                          env=git_env(), capture_output=True, text=True)
    if made.returncode != 0:
        raise RuntimeError("git commit-tree failed: " + made.stderr.strip()[:200])
    return made.stdout.strip()


class NotSent(RuntimeError):
    """The push did not start, so nothing went to origin."""


def push_value(root, ref, expected, sha, timeout=None):
    """The push half of swap(), for a commit from make_value(). Raises NotSent
    when the push itself cannot start, and Unconfirmed when it may still land
    (it gave no answer, or origin could not be asked after it failed)."""
    timeout = timeout or NET_TIMEOUT_S
    env = git_env()
    push = ["git", "-C", root, "push", "-q", "--force-with-lease=%s:%s" % (ref, expected or ""), "origin",
            "%s:%s" % (sha, ref)]
    try:
        p = _origin(push, timeout, env=env)
    except OSError as why:
        raise NotSent("git push could not start: %s" % why)
    except RuntimeError as error:
        # Only git was stopped: its helper may still hand the push to origin.
        if landed(root, ref, sha, min(timeout, PEEK_TIMEOUT_S)):
            return True
        raise Unconfirmed(str(error))
    if p.returncode == 0:
        return True
    # A push can land and still exit non-zero: ask origin before calling it lost.
    held = holds(root, ref, sha, min(timeout, PEEK_TIMEOUT_S))
    if held is None:
        raise Unconfirmed("the push failed and origin could not be asked whether it landed: "
                          + p.stderr.strip()[:200])
    return held


def read_orders(root, name, timeout=None):
    """(sha, dict) for one machine's orders ref: {"orders": [...]}."""
    return read_swapped(root, ORDERS_PREFIX + name, timeout)


def write_orders(root, name, expected, data, timeout=None):
    """Compare-and-swap update to one machine's orders ref."""
    return swap(root, ORDERS_PREFIX + name, expected, data, timeout)


def read_results(root, name, timeout=None):
    """(sha, dict) for one machine's results ref: {"results": [...], "pending": {...}}."""
    return read_swapped(root, RESULTS_PREFIX + name, timeout)


def write_results(root, name, expected, data, timeout=None):
    """Compare-and-swap update to one machine's results ref."""
    return swap(root, RESULTS_PREFIX + name, expected, data, timeout)


def read_inbox(root, name, timeout=None):
    """(sha, dict) for one machine's owner-reply inbox ref, as sealed by delegate.py."""
    return read_swapped(root, INBOX_PREFIX + name, timeout)


def write_inbox(root, name, expected, sha, timeout=None):
    """Compare-and-swap of one machine's owner-reply inbox ref to `sha`, made by make_value()."""
    return push_value(root, INBOX_PREFIX + name, expected, sha, timeout)
