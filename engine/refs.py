"""refs: small facts every machine must agree on, kept on the code host.

Each fact is a git ref on origin whose tip is an empty commit with JSON as its
message. A new value is a child of the commit it was read from and is pushed
WITHOUT force, so origin accepts it only if nobody moved the ref in between: a
compare-and-swap. Two machines can never both win.

Nothing here touches a working tree or a branch.

Orders and their results (orders.py) are written with swap() instead: the new
value is a commit with no parent, and origin takes it only while the ref still
holds the value it was read at. That is a compare-and-swap too, and the ref
keeps no history. What orders.py writes there is sealed (seal.py), ciphertext
only: a code host may keep a replaced commit fetchable by its id, and the seal
is what keeps that unreadable.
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


def read(root, ref):
    """(sha, dict) from origin, (None, None) when the ref does not exist yet.
    Raises RuntimeError when origin can't be reached: callers must then do
    nothing, never guess."""
    p = sh(["git", "-C", root, "ls-remote", "origin", ref], check=False)
    if p.returncode != 0:
        raise RuntimeError("cannot reach origin: " + p.stderr.strip()[:200])
    if not p.stdout.strip():
        return None, None
    sha = p.stdout.split()[0]
    sh(["git", "-C", root, "fetch", "-q", "--no-tags", "origin", ref])
    msg = sh(["git", "-C", root, "log", "-1", "--format=%B", sha]).stdout.strip()
    try:
        data = json.loads(msg)
    except ValueError:
        data = {}
    return sha, data if isinstance(data, dict) else {}


def write(root, ref, parent, data):
    """Compare-and-swap: True when origin took it, False when the ref moved."""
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
    return landed(root, ref, sha)


def landed(root, ref, sha):
    q = sh(["git", "-C", root, "ls-remote", "origin", ref], check=False)
    return q.returncode == 0 and q.stdout.split()[:1] == [sha]


def fetch_checkins(root):
    """Every check-in on origin, as dicts with "sha" and "ref" added. Raises
    RuntimeError when origin can't be reached."""
    p = sh(["git", "-C", root, "fetch", "-q", "--no-tags", "--prune", "origin",
            "+%s*:%s*" % (CHECKIN_PREFIX, CHECKIN_SEEN)], check=False)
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


def check_in(root, name, data):
    """Best effort: True when origin took this machine's check-in."""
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


def read_inbox(root, name):
    """(sha, dict) for one machine's ephemeral owner-reply inbox ref."""
    return read(root, INBOX_PREFIX + name)


def write_inbox(root, name, parent, data):
    """Compare-and-swap update to one machine's ephemeral owner-reply inbox ref."""
    return write(root, INBOX_PREFIX + name, parent, data)


# --- refs that keep no history: orders and results ---------------------------------

PEEK_TIMEOUT_S = 20


def peek(root, ref):
    """The commit origin holds for `ref`, None when it does not exist: one
    cheap call, nothing fetched, never longer than PEEK_TIMEOUT_S. Raises
    RuntimeError when origin can't be reached in that time."""
    try:
        p = subprocess.run(["git", "-C", root, "ls-remote", "origin", ref], capture_output=True, text=True,
                           timeout=PEEK_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise RuntimeError("cannot reach origin: no answer within %d s" % PEEK_TIMEOUT_S)
    if p.returncode != 0:
        raise RuntimeError("cannot reach origin: " + p.stderr.strip()[:200])
    return p.stdout.split()[0] if p.stdout.strip() else None


def read_swapped(root, ref):
    """(sha, dict) for a ref written by swap(), (None, None) when it does not
    exist yet. The ref is fetched into a local copy and read from there, so the
    sha and the value always belong together even if the ref moves between the
    two calls (its old value has no child to bring it along). Raises
    RuntimeError when origin can't be reached."""
    if peek(root, ref) is None:
        return None, None
    local = SEEN + ref[len("refs/zuuba/"):]
    p = sh(["git", "-C", root, "fetch", "-q", "--no-tags", "origin", "+%s:%s" % (ref, local)], check=False)
    if p.returncode != 0:
        raise RuntimeError("cannot read %s from origin: %s" % (ref, p.stderr.strip()[:200]))
    sha = sh(["git", "-C", root, "rev-parse", local]).stdout.strip()
    msg = sh(["git", "-C", root, "log", "-1", "--format=%B", sha]).stdout.strip()
    try:
        data = json.loads(msg)
    except ValueError:
        data = {}
    return sha, data if isinstance(data, dict) else {}


def swap(root, ref, expected, data):
    """Compare-and-swap that keeps no history: True when origin took `data`,
    False when the ref no longer holds `expected` (None: when it has come to
    exist). The value goes to git on standard input, so its size is never
    limited by the length of a command line."""
    env = git_env()
    made = subprocess.run(["git", "-C", root, "commit-tree", EMPTY_TREE, "-F", "-"], input=json.dumps(data, sort_keys=True),
                          env=env, capture_output=True, text=True)
    if made.returncode != 0:
        raise RuntimeError("git commit-tree failed: " + made.stderr.strip()[:200])
    sha = made.stdout.strip()
    p = sh(["git", "-C", root, "push", "-q", "--force-with-lease=%s:%s" % (ref, expected or ""), "origin",
            "%s:%s" % (sha, ref)], check=False, env=env)
    return p.returncode == 0 or landed(root, ref, sha)


def read_orders(root, name):
    """(sha, dict) for one machine's orders ref: {"orders": [...]}."""
    return read_swapped(root, ORDERS_PREFIX + name)


def write_orders(root, name, expected, data):
    """Compare-and-swap update to one machine's orders ref."""
    return swap(root, ORDERS_PREFIX + name, expected, data)


def read_results(root, name):
    """(sha, dict) for one machine's results ref: {"results": [...], "pending": {...}}."""
    return read_swapped(root, RESULTS_PREFIX + name)


def write_results(root, name, expected, data):
    """Compare-and-swap update to one machine's results ref."""
    return swap(root, RESULTS_PREFIX + name, expected, data)
