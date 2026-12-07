"""capacity: can this machine take another worker right now?"""

import fcntl
import os

from base import sh


def live(s):
    return s["state"] != "ended"


def linked_worktrees(root):
    """Every working copy of the project on this machine, the main checkout first."""
    p = sh(["git", "-C", root, "worktree", "list", "--porcelain"], check=False)
    return [os.path.realpath(line[len("worktree "):]) for line in p.stdout.splitlines() if line.startswith("worktree ")]


def check_queue(ctx):
    """How busy the queue for the checks is: each run holds a lock on one of
    slot-1..slot-N in the slot folder, and each waiting run leaves a ticket in
    its queue folder."""
    slots = ctx.entry["check_slots"]
    slot_dir = ctx.check_slot_dir()
    held = 0
    for i in range(1, slots + 1):
        path = os.path.join(slot_dir, "slot-%d" % i)
        if not os.path.exists(path):
            continue
        try:
            fd = os.open(path, os.O_RDWR)
        except OSError:
            continue
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            held += 1
        finally:
            os.close(fd)
    qdir = os.path.join(slot_dir, "queue")
    waiting = len([n for n in os.listdir(qdir) if not n.startswith(".")]) if os.path.isdir(qdir) else 0
    return {"slots": slots, "held": held, "waiting": waiting}


def machine_load(ctx):
    sessions = ctx.all_sessions()
    workers = [s for s in sessions if ctx.worker_re.match(s["name"])]
    live_workers = [w for w in workers if live(w)]
    max_workers = ctx.entry["max_workers"]
    min_free = ctx.entry["min_free_memory_percent"]
    max_wt = ctx.entry["max_worktrees"]
    free = ctx.mach.free_memory_percent()
    reasons = []
    if len(live_workers) >= max_workers:
        reasons.append("%d of %d workers already running" % (len(live_workers), max_workers))
    if free is not None and free < min_free:
        reasons.append("free memory %d%% is under %d%%" % (free, min_free))
    # The main checkout and Zuuba's own merge tree don't count against the cap.
    worktrees = [w for w in linked_worktrees(ctx.checkout)[1:] if w != ctx.merge_tree]
    if len(worktrees) >= max_wt:
        reasons.append("%d worktrees open (cap %d): run the worktree cleanup" % (len(worktrees), max_wt))
    return {
        "ok": True,
        "machine": ctx.name,
        "can_dispatch": not reasons,
        "why_not": reasons,
        "workers": [{"name": w["name"], "state": w["state"], "waiting_for": w["waiting_for"],
                     "cwd": w["cwd"], "started_at": w["started_at"]} for w in live_workers],
        # A worker blocked on something it cannot answer itself: the main "stuck" signal.
        "needs_input": [w["name"] for w in live_workers if w["state"] == "waiting"],
        "other_sessions": len(sessions) - len(workers),
        "check_queue": check_queue(ctx),
        "free_memory_percent": free,
        "max_workers": max_workers,
        "worktrees": len(worktrees),
        "max_worktrees": max_wt,
    }
