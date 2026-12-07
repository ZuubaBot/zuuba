"""worktrees: remove working copies and local branches whose work is finished.

Every piece of work gets a worktree and a branch, and nothing takes them away
when it lands. Left alone they pile up until the machine's cap on worktrees
stops new work. `worktrees clean` is the one owner of when one goes.

A worktree is removed only when ALL of these hold:

  1. Its work has landed.
       * its branch was merged as a change on the code host, and the branch's
         tip is that change's head or behind it (a squash merge leaves the
         branch's own commits off the main branch, so git alone cannot tell);
       * or its tip is a commit of a merged change, and of no change still
         open (a checkout made to review someone's change);
       * or it has no commits of its own and the main branch has moved past
         it, and it was pushed at least once;
       * a tree on no branch: its commit is on the main branch, or is a
         commit of a merged change and of no open one.
  2. Nothing is left in it: no uncommitted or untracked file, and no commit
     past what landed.
  3. Nobody is using it: it is not locked, no running process and no live
     session has its working folder inside it, and nothing in it has changed
     for the idle time (3 hours unless the profile says otherwise). A session
     that merged a few minutes ago may still be following up; its tree waits.
     A lock on a tree whose change merged longer ago than the idle time is
     taken for one a dead session left behind.

A local branch with no worktree needs only 1.

Never removed, whatever else holds: the main checkout, the branch it has
open, the main branch, and Zuuba's own merge tree.

Anything that cannot be proven keeps the worktree. Without a way to see
running processes no worktree is removed at all; when the code host cannot be
asked, only what git alone proves is removed. git does the removing, and git
itself refuses a tree with uncommitted work.
"""

import datetime as dt
import fcntl
import os
import subprocess

import codehost
from base import now_utc, out, read_json, sh, write_json
from capacity import live

IDLE_HOURS = 3
QUIET = {"GIT_OPTIONAL_LOCKS": "0"}   # a status read must not itself look like activity


def git(root, *args):
    return sh(["git", "-C", root] + list(args), check=False, env=dict(os.environ, **QUIET))


def trees(root):
    """Every worktree, the main checkout first: dicts with "path", "head",
    "branch" (None on no branch) and "locked"."""
    rows, row = [], None
    for line in git(root, "worktree", "list", "--porcelain").stdout.splitlines() + [""]:
        if line.startswith("worktree "):
            row = {"path": os.path.realpath(line[len("worktree "):]), "head": None, "branch": None, "locked": False}
        elif row is None:
            continue
        elif line.startswith("HEAD "):
            row["head"] = line[5:]
        elif line.startswith("branch refs/heads/"):
            row["branch"] = line[len("branch refs/heads/"):]
        elif line == "":
            rows.append(row)
            row = None
    for row in rows[1:]:
        row["locked"] = locked(row["path"])
    return rows


def admin_dir(path):
    p = git(path, "rev-parse", "--git-dir")
    return os.path.realpath(os.path.join(path, p.stdout.strip())) if p.returncode == 0 and p.stdout.strip() else None


def locked(path):
    """Read from git's own lock file, which every version of git writes."""
    admin = admin_dir(path)
    return bool(admin) and os.path.exists(os.path.join(admin, "locked"))


def dirty(path):
    """Uncommitted or untracked work. A status that cannot be read counts as dirty."""
    p = git(path, "status", "--porcelain")
    return p.returncode != 0 or bool(p.stdout.strip())


def busy_folders():
    """The working folder of every running process, or None when they cannot
    be read: the cleanup is then blind and removes no worktree."""
    try:
        p = subprocess.run(["lsof", "-d", "cwd", "-Fn"], capture_output=True, text=True)
    except OSError:
        return None
    found = {os.path.realpath(line[1:]) for line in p.stdout.splitlines() if line.startswith("n/")}
    return found or None


def session_folders(ctx):
    """Where each live session of the AI tool is working. Best effort: the
    process list above already covers a session that is running."""
    try:
        return {os.path.realpath(s["cwd"]) for s in ctx.all_sessions() if live(s) and s.get("cwd")}
    except Exception:
        return set()


def inside(folders, path):
    return any(f == path or f.startswith(path + os.sep) for f in folders)


def last_touched(path):
    """When anything in the worktree last changed: its files, its folders,
    its index and what it has checked out. Files git ignores are not walked
    (a dependency folder can hold a hundred thousand), but making or removing
    one changes the folder it sits in, and that is seen."""
    newest, seen = 0.0, set()

    def look(p):
        nonlocal newest
        try:
            newest = max(newest, os.lstat(p).st_mtime)
        except OSError:
            pass
    admin = admin_dir(path)
    for name in ("HEAD", "index", "ORIG_HEAD", os.path.join("logs", "HEAD")):
        if admin:
            look(os.path.join(admin, name))
    look(path)
    try:
        for name in os.listdir(path):
            look(os.path.join(path, name))
    except OSError:
        pass
    for name in git(path, "ls-files", "-z").stdout.split("\0"):
        if not name:
            continue
        look(os.path.join(path, name))
        folder = os.path.dirname(name)
        while folder and folder not in seen:
            seen.add(folder)
            look(os.path.join(path, folder))
            folder = os.path.dirname(folder)
    return newest


def hours_since(iso, now):
    try:
        when = dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return (now - when).total_seconds() / 3600
    except (ValueError, TypeError):
        return None


class Cleanup:
    def __init__(self, ctx, now):
        self.ctx, self.root, self.now = ctx, ctx.checkout, now
        self.idle_hours = (ctx.profile["code_home"].get("worktrees") or {}).get("idle_hours", IDLE_HOURS)
        self.host_ok, self.host_error = True, None
        self.landed_ref = next((r for r in ("refs/remotes/origin/" + ctx.main, "refs/heads/" + ctx.main)
                                if git(self.root, "rev-parse", "--verify", "-q", r).returncode == 0), None)
        self.sessions = session_folders(ctx)
        self.read_processes()

    def read_processes(self):
        self.processes = busy_folders()

    # --- is anybody using it? -------------------------------------------------------

    def in_use(self, path):
        """Why the tree must stay for now, or None."""
        if self.processes is None:
            return "running processes cannot be read on this machine, so nothing shows it is unused"
        if inside(self.processes, path):
            return "a process is working inside it"
        if inside(self.sessions, path):
            return "a session is working inside it"
        idle = (self.now.timestamp() - last_touched(path)) / 3600
        if idle < self.idle_hours:
            return "touched in the last %sh" % self.idle_hours
        return None

    # --- has its work landed? -------------------------------------------------------

    def within(self, tip, head, number):
        """Is `tip` the change's head, or behind it? Then nothing on the
        branch is missing from what landed."""
        if tip == head:
            return True
        if git(self.root, "cat-file", "-e", head + "^{commit}").returncode != 0:
            if git(self.root, "fetch", "-q", "--no-tags", "origin", "pull/%s/head" % number).returncode != 0:
                return False
        return git(self.root, "merge-base", "--is-ancestor", tip, head).returncode == 0

    def merged_from(self, branch):
        if not self.host_ok:
            return None
        try:
            return codehost.merged_from(self.ctx, branch)
        except RuntimeError as e:
            # Not to be reached: say so once and go on with what git can prove.
            self.host_ok, self.host_error = False, str(e)
            return None

    def by_commit(self, commit):
        """What the code host says of a commit: (the merged change it landed
        in or None, why it has not landed or None). A commit that is also in
        a change still open has not landed."""
        if not self.host_ok:
            return None, None
        try:
            changes = codehost.changes_holding(self.ctx, commit)
        except RuntimeError:
            return None, None   # a commit the code host has never seen
        still_open = [c for c in changes if c["open"]]
        if still_open:
            return None, "its change #%s is still open" % still_open[0]["number"]
        merged = [c for c in changes if c["merged_at"]]
        return (merged[-1] if merged else None), None

    def pushed(self, branch, upstream):
        """Was this branch ever pushed? A branch made from the main branch
        follows it from birth, which is not a push."""
        mains = ("refs/remotes/origin/" + self.ctx.main, "refs/heads/" + self.ctx.main)
        return (bool(upstream) and upstream not in mains) or \
            git(self.root, "rev-parse", "--verify", "-q", "refs/remotes/origin/" + branch).returncode == 0

    def branch_landed(self, branch, tip, has_tree, pushed):
        """(landed, why, when it merged or None)."""
        change = self.merged_from(branch)
        if change and change.get("head"):
            if self.within(tip, change["head"], change["number"]):
                return True, "merged as #%s" % change["number"], change.get("at")
            return False, "has commits made after #%s merged" % change["number"], None
        if not self.landed_ref:
            return False, "the main branch cannot be found here", None
        ahead = git(self.root, "rev-list", "--count", "%s..%s" % (self.landed_ref, tip)).stdout.strip()
        behind = git(self.root, "rev-list", "--count", "%s..%s" % (tip, self.landed_ref)).stdout.strip()
        if ahead != "0":
            # Commits of its own. Only the code host can say they landed: a
            # checkout made to review a change sits on that change's commits.
            change, why_not = self.by_commit(tip)
            if change:
                return True, "its commit landed in #%s" % change["number"], change["merged_at"]
            return False, why_not or "has commits that have not landed", None
        # Nothing of its own: its tip is a commit of the main branch. The code
        # host is NOT asked about that commit. It landed long ago as somebody
        # else's change, and that says nothing about a branch started from it.
        if behind == "0":
            return False, "fresh: at the main branch's tip with no commits yet", None
        if has_tree and not pushed:
            return False, "never pushed and no merged change: work that is only here", None
        return True, "has no commits of its own and the main branch has moved past it", None

    def detached_landed(self, head):
        if self.landed_ref and git(self.root, "merge-base", "--is-ancestor", head, self.landed_ref).returncode == 0:
            return True, "its commit is on the main branch"
        change, why_not = self.by_commit(head)
        if change:
            return True, "its commit landed in #%s" % change["number"]
        return False, why_not or "its commit is not on the main branch or in a merged change"

    # --- the plan -------------------------------------------------------------------

    def plan(self):
        """(to_remove, kept): each item {"branch", "worktree", "why"}; an item
        to remove also carries "tip" and "stale_lock"."""
        ctx, to_remove, kept = self.ctx, [], []
        rows = trees(self.root)
        # Never judged at all: the main checkout, and Zuuba's own merge tree.
        ours = [t for t in rows[1:] if t["path"] == ctx.merge_tree]
        linked = [t for t in rows[1:] if os.path.isdir(t["path"]) and t not in ours]
        by_branch = {t["branch"]: t for t in linked if t["branch"]}
        never = {ctx.main, rows[0]["branch"]} | {t["branch"] for t in ours}
        kept += [{"branch": t["branch"], "worktree": t["path"], "why": "Zuuba's own merge tree"} for t in ours]
        refs = git(self.root, "for-each-ref", "--format=%(refname:short)%09%(objectname)%09%(upstream)", "refs/heads/")
        for line in refs.stdout.splitlines():
            branch, tip, upstream = (line.split("\t") + ["", ""])[:3]
            if branch in never:
                continue
            tree = by_branch.get(branch)
            item = {"branch": branch, "worktree": tree["path"] if tree else None}
            if tree and dirty(tree["path"]):
                kept.append(dict(item, why="has uncommitted work"))
                continue
            why = tree and self.in_use(tree["path"])
            if why:
                kept.append(dict(item, why=why))
                continue
            landed, why, merged_at = self.branch_landed(branch, tip, bool(tree), self.pushed(branch, upstream))
            if not landed:
                kept.append(dict(item, why=why))
                continue
            stale = False
            if tree and tree["locked"]:
                age = hours_since(merged_at, self.now) if merged_at else None
                if age is None or age < self.idle_hours:
                    kept.append(dict(item, why="locked" if age is None else
                                     "locked, and its change merged only %dh ago" % age))
                    continue
                stale = True
            to_remove.append(dict(item, why=why, tip=tip, stale_lock=stale))
        for tree in linked:
            if tree["branch"]:
                continue
            item = {"branch": None, "worktree": tree["path"]}
            if dirty(tree["path"]):
                why = "has uncommitted work"
            elif tree["locked"]:
                why = "locked"
            else:
                why = self.in_use(tree["path"])
            if why:
                kept.append(dict(item, why=why))
                continue
            landed, why = self.detached_landed(tree["head"])
            if landed:
                to_remove.append(dict(item, why=why, tip=tree["head"], stale_lock=False))
            else:
                kept.append(dict(item, why=why))
        return to_remove, kept

    # --- removing -------------------------------------------------------------------

    def remove_tree(self, item):
        """Remove one worktree after looking once more, at the last moment,
        that nothing changed since it was judged. Returns why not, or None."""
        path = item["worktree"]
        if path in (self.root, self.ctx.merge_tree):
            return "never removed"
        if dirty(path):
            return "work appeared in it while the cleanup ran"
        if locked(path) and not item["stale_lock"]:
            return "it was locked while the cleanup ran"
        self.read_processes()
        why = self.in_use(path)
        if why:
            return "became active while the cleanup ran (%s)" % why
        if item["stale_lock"]:
            git(self.root, "worktree", "unlock", path)
        # No --force: git itself refuses a tree with uncommitted work.
        p = git(self.root, "worktree", "remove", path)
        if p.returncode != 0:
            if item["stale_lock"]:
                git(self.root, "worktree", "lock", path)
            return "git would not remove it: %s" % " ".join(p.stderr.split())[:200]
        return None

    def remove_branch(self, item):
        # Only if it still points where it was judged: a commit made meanwhile keeps it.
        p = git(self.root, "update-ref", "-d", "refs/heads/" + item["branch"], item["tip"])
        if p.returncode != 0:
            return "the branch moved while the cleanup ran"
        git(self.root, "config", "--remove-section", "branch.%s" % item["branch"])
        return None


def cmd_worktrees(ctx, args):
    now = now_utc()
    stamp = ctx.path("worktrees-clean.json")
    if args.if_older_than is not None and not args.dry_run:
        age = hours_since(read_json(stamp).get("at"), now)
        if age is not None and 0 <= age * 60 < args.if_older_than:
            out(ctx.answer({"ok": True, "ran": False, "why": "the last cleanup ran %d minutes ago" % (age * 60)}))
            return
    lock = open(ctx.path("worktrees.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        out(ctx.answer({"ok": True, "ran": False, "why": "another cleanup is running on this machine"}))
        return
    try:
        if not args.dry_run:
            write_json(stamp, {"at": now.isoformat()})
        git(ctx.checkout, "fetch", "-q", "--no-tags", "origin", ctx.main)
        cleanup = Cleanup(ctx, now)
        to_remove, kept = cleanup.plan()
        removed = []
        for item in ([] if args.dry_run else to_remove):
            branch, path = item["branch"], item["worktree"]
            why_not = path and cleanup.remove_tree(item)
            if why_not:
                # A branch whose worktree stays must stay too.
                kept.append({"branch": branch, "worktree": path, "why": why_not})
                continue
            why_not = branch and cleanup.remove_branch(item)
            if why_not:
                kept.append({"branch": branch, "worktree": None, "why": why_not})
                branch = None
            if branch or path:
                removed.append({"branch": branch, "worktree": path, "why": item["why"]})
        if not args.dry_run:
            git(ctx.checkout, "worktree", "prune")
        notes = []
        if not cleanup.host_ok:
            notes.append("the code host could not be asked (%s): only what git alone proves was considered, so a "
                         "branch that landed as a squash merge is still here" % cleanup.host_error)
        if cleanup.processes is None:
            notes.append("running processes cannot be read on this machine, so no worktree was removed")
        plan = [{"branch": i["branch"], "worktree": i["worktree"], "why": i["why"]} for i in to_remove]
        out(ctx.answer({"ok": True, "ran": True, "dry_run": bool(args.dry_run), "idle_hours": cleanup.idle_hours,
                        "would_remove": plan if args.dry_run else [], "removed": removed, "kept": kept,
                        "code_host": cleanup.host_ok, "notes": notes}))
    finally:
        lock.close()
