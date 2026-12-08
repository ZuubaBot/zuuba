"""refs: small facts every machine must agree on, kept on the code host.

Each fact is a git ref on origin whose tip is an empty commit with JSON as its
message. A new value is a child of the commit it was read from and is pushed
WITHOUT force, so origin accepts it only if nobody moved the ref in between: a
compare-and-swap. Two machines can never both win.

Nothing here touches a working tree or a branch.
"""

import json
import os

from base import sh

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
GIT_ID = {"GIT_AUTHOR_NAME": "Zuuba", "GIT_AUTHOR_EMAIL": "zuuba@localhost",
          "GIT_COMMITTER_NAME": "Zuuba", "GIT_COMMITTER_EMAIL": "zuuba@localhost"}

LEASE = "refs/zuuba/lease"
SHARED = "refs/zuuba/shared"
CHECKIN_PREFIX = "refs/zuuba/checkin/"
CHECKIN_SEEN = "refs/zuuba/seen/checkin/"  # local copies, fetched with --prune
INBOX_PREFIX = "refs/zuuba/inbox/"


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
