"""`zuuba worktrees clean`: a worktree goes only when its work has landed,
nothing is left in it, and nobody is using it.

One project (a bare origin and one machine's clone) holds a worktree for each
case, and the stand-in code host answers from files. The clock is moved four
hours on, so every tree counts as idle unless the test touches it; the ones
left fresh, dirty, locked or with a process inside must survive however
finished their work is.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import datetime as dt
import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as k  # noqa: E402
from testkit import World, git, session  # noqa: E402

NO_LSOF = shutil.which("lsof") is None
LONG_AGO = "2026-01-01T00:00:00Z"


def later(hours=4.0):
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=hours)).isoformat()


def commit(tree, name):
    with open(os.path.join(tree, name), "w") as fh:
        fh.write(name + "\n")
    git(tree, "add", name)
    git(tree, "commit", "-q", "-m", name)
    return git(tree, "rev-parse", "HEAD")


class Project:
    def __init__(self, case):
        self.case = case
        self.world = World(case)
        self.box = self.world.machine("maca")
        self.repo = self.box.repo

    def tree(self, name, branch=None):
        """A worktree off the main branch: on a new branch, or on none."""
        path = os.path.join(self.box.dir, "trees", name)
        if branch:
            git(self.repo, "worktree", "add", "-q", "-b", branch, path, "origin/main")
        else:
            git(self.repo, "worktree", "add", "-q", "--detach", path, "origin/main")
        return path

    def host(self, name, data):
        with open(os.path.join(self.box.dir, name), "w") as fh:
            json.dump(data, fh)

    def merged(self, branch, number, head, at=LONG_AGO):
        """The code host merged a change made from this branch."""
        self.host("merged-%s.json" % branch.replace("/", "_"), [{"number": number, "headRefOid": head, "mergedAt": at}])

    def holds(self, sha, number, state="closed", merged_at=LONG_AGO):
        """The code host ties this commit to a change."""
        self.host("commit-%s.json" % sha, [{"number": number, "state": state, "merged_at": merged_at}])

    def lock(self, tree):
        git(self.repo, "worktree", "lock", tree)

    def main_moves(self):
        commit(self.world.seed, "next-%d.txt" % time.time_ns())
        git(self.world.seed, "push", "-q", "origin", "main")
        git(self.repo, "fetch", "-q", "origin", "main")

    def clean(self, *args, **env):
        r = self.box.run("worktrees", "clean", *args, **dict({"ZUUBA_TEST_NOW": later()}, **env))
        self.case.assertEqual(r.status, 0, r)
        return r.json

    def branches(self):
        return set(git(self.repo, "for-each-ref", "--format=%(refname:short)", "refs/heads/").split())


def why(answer, name):
    """Why the tree or branch of that name was kept."""
    for item in answer["kept"]:
        if name in (item["branch"], os.path.basename(item["worktree"] or "")):
            return item["why"]
    raise AssertionError("%s was not kept: %s" % (name, answer))


@unittest.skipIf(NO_LSOF, "lsof is not installed")
class FinishedAndIdle(unittest.TestCase):
    def test_removes_only_worktrees_whose_work_landed_with_nothing_left_and_nobody_inside(self):
        p = Project(self)
        t = {}

        # A branch whose change merged as a squash, tip at the change's head: goes.
        t["own-merged"] = p.tree("own-merged", "feature/done")
        p.merged("feature/done", 201, commit(t["own-merged"], "done.txt"))

        # The same, with a commit made after the merge: stays.
        t["own-follow-up"] = p.tree("own-follow-up", "feature/follow")
        p.merged("feature/follow", 202, commit(t["own-follow-up"], "follow.txt"))
        commit(t["own-follow-up"], "follow-2.txt")

        # A branch behind the head its change merged at (the rest was pushed from elsewhere): goes.
        t["own-behind"] = p.tree("own-behind", "feature/behind")
        commit(t["own-behind"], "behind.txt")
        git(t["own-behind"], "push", "-q", "origin", "feature/behind")
        seed = p.world.seed                                   # "elsewhere": this machine never has that commit
        git(seed, "fetch", "-q", "origin", "feature/behind")
        git(seed, "checkout", "-q", "--detach", "FETCH_HEAD")
        head = commit(seed, "pushed-elsewhere.txt")
        git(seed, "push", "-q", "origin", "%s:refs/pull/203/head" % head)
        git(seed, "checkout", "-q", "main")
        p.merged("feature/behind", 203, head)

        # A checkout made to review a change that has since merged: goes.
        t["review-merged"] = p.tree("review-merged", "review-101")
        p.holds(commit(t["review-merged"], "r101.txt"), 101)

        # A checkout of a change that is still open: stays.
        t["review-open"] = p.tree("review-open", "review-102")
        p.holds(commit(t["review-open"], "r102.txt"), 102, state="open", merged_at=None)

        # A checkout of a change that was closed without merging: its work did not land. Stays.
        t["review-closed"] = p.tree("review-closed", "review-108")
        p.holds(commit(t["review-closed"], "r108.txt"), 108, merged_at=None)

        # Merged, but with a file nobody committed: stays.
        t["review-dirty"] = p.tree("review-dirty", "review-103")
        p.holds(commit(t["review-dirty"], "r103.txt"), 103)
        with open(os.path.join(t["review-dirty"], "notes.txt"), "w") as fh:
            fh.write("work in progress\n")

        # Merged, but touched a moment ago (on the moved clock): stays until idle.
        t["review-fresh"] = p.tree("review-fresh", "review-104")
        p.holds(commit(t["review-fresh"], "r104.txt"), 104)
        soon = time.time() + 3.5 * 3600
        os.utime(os.path.join(t["review-fresh"], "r104.txt"), (soon, soon))

        # Merged, with a commit of its own on top: stays.
        t["review-ahead"] = p.tree("review-ahead", "review-105")
        p.holds(commit(t["review-ahead"], "r105.txt"), 105)
        commit(t["review-ahead"], "r105-follow-up.txt")

        # Locked by a session that died, change merged long ago: goes.
        t["stale-lock"] = p.tree("stale-lock", "review-106")
        p.holds(commit(t["stale-lock"], "r106.txt"), 106)
        p.lock(t["stale-lock"])

        # Locked, change merged an hour ago (on the moved clock): the lock may be live. Stays.
        t["recent-lock"] = p.tree("recent-lock", "review-107")
        recent = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        p.holds(commit(t["recent-lock"], "r107.txt"), 107, merged_at=recent)
        p.lock(t["recent-lock"])

        # On no branch, at a commit the main branch has: goes.
        t["detached-main"] = p.tree("detached-main")

        # The same with a process working inside, at the top or in a folder below: stays.
        t["detached-busy"] = p.tree("detached-busy")
        t["detached-busy-below"] = p.tree("detached-busy-below")
        os.makedirs(os.path.join(t["detached-busy-below"], "apps", "web"))

        # The same, locked: stays.
        t["detached-locked"] = p.tree("detached-locked")
        p.lock(t["detached-locked"])

        # On no branch, at a commit only this tree holds: stays.
        t["detached-local"] = p.tree("detached-local")
        commit(t["detached-local"], "only-here.txt")

        # On no branch, at the head of a merged change: goes.
        t["detached-change"] = p.tree("detached-change")
        p.holds(commit(t["detached-change"], "change-head.txt"), 109)

        # A session of the AI tool working inside, as its tool reports it: stays.
        t["session-inside"] = p.tree("session-inside")
        p.box.set_sessions([session("mine-4", cwd=os.path.join(t["session-inside"]))])

        sleepers = [subprocess.Popen(["sleep", "60"], cwd=cwd) for cwd in
                    (t["detached-busy"], os.path.join(t["detached-busy-below"], "apps", "web"))]
        try:
            go = {"own-merged", "own-behind", "review-merged", "stale-lock", "detached-main", "detached-change"}

            plan = p.clean("--dry-run")
            self.assertTrue(plan["dry_run"])
            for name, path in t.items():
                self.assertTrue(os.path.isdir(path), "the dry run removed " + name)
            self.assertEqual({os.path.basename(i["worktree"]) for i in plan["would_remove"]}, go)
            self.assertEqual(plan["removed"], [])
            reasons = {os.path.basename(i["worktree"]): i["why"] for i in plan["would_remove"]}
            self.assertEqual((reasons["own-merged"], reasons["review-merged"], reasons["detached-main"]),
                             ("merged as #201", "its commit landed in #101", "its commit is on the main branch"))
            # Everything kept says why.
            self.assertEqual(why(plan, "own-follow-up"), "has commits made after #202 merged")
            self.assertEqual(why(plan, "review-open"), "its change #102 is still open")
            self.assertEqual(why(plan, "review-closed"), "has commits that have not landed")
            self.assertEqual(why(plan, "review-dirty"), "has uncommitted work")
            self.assertEqual(why(plan, "review-fresh"), "touched in the last 3h")
            self.assertEqual(why(plan, "review-ahead"), "has commits that have not landed")
            self.assertEqual(why(plan, "recent-lock"), "locked, and its change merged only 1h ago")
            self.assertEqual(why(plan, "detached-busy"), "a process is working inside it")
            self.assertEqual(why(plan, "detached-busy-below"), "a process is working inside it")
            self.assertEqual(why(plan, "detached-locked"), "locked")
            self.assertEqual(why(plan, "detached-local"), "its commit is not on the main branch or in a merged change")
            self.assertEqual(why(plan, "session-inside"), "a session is working inside it")

            done = p.clean()
            self.assertEqual({os.path.basename(i["worktree"]) for i in done["removed"]}, go)
            for name, path in t.items():
                self.assertEqual(os.path.isdir(path), name not in go, name)
            # A branch goes with its worktree, and stays with one that stays.
            left = p.branches()
            self.assertFalse({"feature/done", "feature/behind", "review-101", "review-106"} & left)
            self.assertLessEqual({"feature/follow", "review-102", "review-103", "review-104", "review-105",
                                  "review-107", "review-108", "main"}, left)
            self.assertEqual(p.clean()["removed"], [])       # nothing more to take
        finally:
            for s in sleepers:
                s.kill()
                s.wait()

    def test_never_the_main_checkout_the_branch_it_has_open_or_zuubas_own_merge_tree(self):
        p = Project(self)
        git(p.repo, "checkout", "-q", "-b", "work")           # the main checkout sits on a finished branch
        p.merged("work", 301, commit(p.repo, "work.txt"))
        merge_tree = os.path.join(p.repo, ".zuuba", "worktrees", "merge")
        git(p.repo, "worktree", "add", "-q", "--detach", merge_tree, "origin/main")   # idle, clean, landed, unlocked
        p.main_moves()
        done = p.clean()
        self.assertEqual(done["removed"], [])
        self.assertTrue(os.path.isdir(merge_tree))
        self.assertEqual(why(done, "merge"), "Zuuba's own merge tree")
        # Nor a branch somebody opened inside the merge tree, however finished it looks.
        git(merge_tree, "checkout", "-q", "-b", "batch")
        self.assertEqual(p.clean()["removed"], [])
        self.assertLessEqual({"work", "main", "batch"}, p.branches())
        self.assertTrue(os.path.exists(os.path.join(p.repo, "work.txt")))

    def test_a_process_that_moves_in_while_the_cleanup_runs_still_keeps_the_worktree(self):
        p = Project(self)
        tree = p.tree("late")
        # Asking the code host about this branch (before any tree is removed) starts a process inside the tree,
        # after the first reading of what is running.
        git(p.repo, "branch", "aaa-trigger", "origin/main")
        commit(p.world.seed, "moved.txt")
        git(p.world.seed, "push", "-q", "origin", "main")
        real = os.path.join(p.box.bin, "gh-real")
        os.rename(os.path.join(p.box.bin, "gh"), real)
        pid_file = os.path.join(p.box.dir, "moved-in")
        k.write_stub(os.path.join(p.box.bin, "gh"), "#!/bin/sh\ncase \"$*\" in *aaa-trigger*) "
                     "( cd '%s' && exec sleep 30 ) >/dev/null 2>&1 & echo $! > '%s'; sleep 0.3;; esac\n"
                     "exec '%s' \"$@\"\n" % (tree, pid_file, real))
        try:
            done = p.clean()
            self.assertTrue(os.path.isdir(tree), done)
            self.assertEqual(why(done, "late"), "became active while the cleanup ran (a process is working inside it)")
        finally:
            with open(pid_file) as fh:
                subprocess.run(["kill", "-9", fh.read().strip()], capture_output=True)

    def test_when_the_code_host_cannot_be_asked_only_what_git_alone_proves_goes(self):
        p = Project(self)
        squashed = p.tree("squashed", "feature/squashed")
        p.merged("feature/squashed", 401, commit(squashed, "s.txt"))
        on_main = p.tree("on-main")
        done = p.clean(STUB_GH_DOWN="1")
        self.assertFalse(done["code_host"])
        self.assertRegex(done["notes"][0], "code host could not be asked .*only what git alone proves")
        self.assertEqual([os.path.basename(i["worktree"]) for i in done["removed"]], ["on-main"])
        self.assertTrue(os.path.isdir(squashed))
        self.assertEqual(why(done, "squashed"), "has commits that have not landed")
        # Asked again once it answers, the squash-merged one goes too.
        self.assertEqual([i["branch"] for i in p.clean()["removed"]], ["feature/squashed"])


class Branches(unittest.TestCase):
    def test_a_branch_with_no_worktree_goes_when_it_holds_nothing_of_its_own(self):
        p = Project(self)
        git(p.repo, "branch", "left-behind", "origin/main")   # no commits of its own
        git(p.repo, "branch", "fresh", "origin/main")
        p.holds(git(p.repo, "rev-parse", "origin/main"), 500)   # the main branch's own commit came from a change
        git(p.repo, "branch", "with-work", "origin/main")
        git(p.repo, "checkout", "-q", "with-work")
        commit(p.repo, "mine.txt")
        git(p.repo, "checkout", "-q", "main")
        first = p.clean()
        self.assertEqual(first["removed"], [])                 # nothing has moved yet: each could be a fresh start
        self.assertEqual(why(first, "fresh"), "fresh: at the main branch's tip with no commits yet")
        p.main_moves()
        git(p.repo, "branch", "-f", "fresh", "origin/main")
        done = p.clean()
        self.assertEqual(done["removed"], [{"branch": "left-behind", "worktree": None,
                                            "why": "has no commits of its own and the main branch has moved past it"}])
        self.assertEqual(p.branches(), {"main", "fresh", "with-work"})
        self.assertEqual(why(done, "with-work"), "has commits that have not landed")

    @unittest.skipIf(NO_LSOF, "lsof is not installed")
    def test_a_worktree_with_no_commits_stays_until_it_was_pushed_once(self):
        p = Project(self)
        local = p.tree("only-here", "idea")                    # opened hours ago, nothing committed, never pushed
        # The commit it starts from landed long ago as somebody's change. That is not this branch's work landing.
        p.holds(git(local, "rev-parse", "HEAD"), 500)
        pushed = p.tree("pushed", "started")
        git(pushed, "push", "-q", "-u", "origin", "started")
        p.main_moves()
        done = p.clean()
        self.assertEqual([i["branch"] for i in done["removed"]], ["started"])
        self.assertTrue(os.path.isdir(local))
        self.assertEqual(why(done, "idea"), "never pushed and no merged change: work that is only here")


class Blind(unittest.TestCase):
    def test_without_a_way_to_see_running_processes_no_worktree_is_removed(self):
        p = Project(self)
        tree = p.tree("on-main")
        git(p.repo, "branch", "left-behind", "origin/main")
        p.main_moves()
        # A PATH with git and the shell on it, and no lsof.
        done = p.clean(PATH="%s:/usr/bin:/bin" % p.box.bin)
        self.assertTrue(os.path.isdir(tree))
        self.assertRegex(why(done, "on-main"), "running processes cannot be read")
        self.assertRegex(" ".join(done["notes"]), "no worktree was removed")
        # A branch with no worktree has nobody inside it to protect.
        self.assertEqual([i["branch"] for i in done["removed"]], ["left-behind"])


class Often(unittest.TestCase):
    def test_a_cleanup_that_ran_lately_is_not_run_again_and_two_never_run_at_once(self):
        p = Project(self)
        now = later(0)
        first = p.box.run("worktrees", "clean", "--if-older-than", "60", ZUUBA_TEST_NOW=now).json
        self.assertTrue(first["ran"])
        soon = p.box.run("worktrees", "clean", "--if-older-than", "60", ZUUBA_TEST_NOW=later(0.5)).json
        self.assertEqual((soon["ran"], soon["why"]), (False, "the last cleanup ran 30 minutes ago"))
        self.assertTrue(p.box.run("worktrees", "clean", "--if-older-than", "60", ZUUBA_TEST_NOW=later(1.1)).json["ran"])
        self.assertTrue(p.box.run("worktrees", "clean", ZUUBA_TEST_NOW=later(1.2)).json["ran"])   # asked for outright
        # A dry run is not a cleanup: it does not put the next one off.
        fresh = Project(self)
        fresh.box.run("worktrees", "clean", "--dry-run")
        self.assertTrue(fresh.box.run("worktrees", "clean", "--if-older-than", "60").json["ran"])

        with open(os.path.join(p.box.home, "worktrees.lock"), "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            busy = p.box.run("worktrees", "clean").json
        self.assertEqual((busy["ran"], busy["why"]), (False, "another cleanup is running on this machine"))


if __name__ == "__main__":
    unittest.main()
