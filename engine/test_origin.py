"""The engine's contract where a code host is involved: the merge batch, the
profile on the main branch, and the state every machine shares.

Each test has a bare origin and machines cloned from it (testkit.World).

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import json
import os
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as k  # noqa: E402
from testkit import T0, World, git, plus, sandbox  # noqa: E402

GUARD = """import os, sys
bad = os.path.exists('db/migrations/700_x.sql') or os.environ.get('GUARD_ALWAYS_RED')
print('duplicate prefix 700' if bad else 'migrations ok')
sys.exit(1 if bad else 0)
"""


def merge_world(case, **changes):
    """A project with pull requests, each a commit off the base published as
    refs/pull/<n>/head the way the code host does, and one machine."""
    w = World(case, **changes)
    seed = w.seed
    os.makedirs(os.path.join(seed, "scripts"))
    with open(os.path.join(seed, "scripts", "check_migrations.py"), "w") as fh:
        fh.write(GUARD)
    git(seed, "add", "scripts")
    git(seed, "commit", "-q", "-m", "tools")
    git(seed, "push", "-q", "origin", "main")
    base = git(seed, "rev-parse", "HEAD")
    a = w.machine("maca", stub=k.STUB_AI_NAMED)

    def pr(n, path, text, **meta):
        git(seed, "checkout", "-q", "--detach", base)
        os.makedirs(os.path.dirname(os.path.join(seed, path)), exist_ok=True)
        with open(os.path.join(seed, path), "w") as fh:
            fh.write(text)
        git(seed, "add", path)
        git(seed, "commit", "-q", "-m", "pr %d" % n)
        head = git(seed, "rev-parse", "HEAD")
        git(seed, "push", "-q", "origin", "%s:refs/pull/%d/head" % (head, n))
        with open(os.path.join(a.dir, "pr-%d.json" % n), "w") as fh:
            json.dump(dict({"number": n, "state": "OPEN", "isDraft": False, "baseRefName": "main", "headRefOid": head,
                            "title": "PR %d" % n, "files": [{"path": path}]}, **meta), fh)
        return head
    heads = {1: pr(1, "a.txt", "one from pr1\n"),
             2: pr(2, "a.txt", "one from pr2\n"),
             3: pr(3, "c.txt", "closed\n", state="MERGED"),
             4: pr(4, "d.txt", "draft\n", isDraft=True),
             5: pr(5, "e.txt", "other base\n", baseRefName="develop"),
             6: pr(6, "b.txt", "two\n"),
             9: pr(9, "db/migrations/700_x.sql", "select 1;\n")}
    git(seed, "checkout", "-q", "main")
    return w, a, heads


def read(path):
    with open(path) as fh:
        return fh.read()


class MergeBatch(unittest.TestCase):
    def test_takes_only_open_ready_main_based_prs_that_merge_cleanly_from_main_every_time(self):
        w, a, heads = merge_world(self)
        wt = os.path.join(a.repo, ".zuuba", "worktrees", "merge")
        r = a.run("merge-batch", "1", "2", "3", "4", "5", "6", "7")
        self.assertEqual(r.status, 0, r)
        self.assertEqual([(p["pr"], p["head"]) for p in r.json["included"]], [(1, heads[1]), (6, heads[6])])
        why = {e["pr"]: e for e in r.json["excluded"]}
        self.assertEqual(sorted(why), [2, 3, 4, 5, 7])
        self.assertRegex(why[2]["why"], "conflicts")
        self.assertEqual(why[2]["files"], ["a.txt"])
        self.assertRegex(why[3]["why"], "MERGED")
        self.assertRegex(why[4]["why"], "draft")
        self.assertRegex(why[5]["why"], "develop, not main")
        self.assertRegex(why[7]["why"], "could not read")
        self.assertEqual(r.json["path"], wt)
        self.assertEqual(r.json["base"], git(a.repo, "rev-parse", "origin/main"))
        self.assertEqual(read(os.path.join(wt, "a.txt")), "one from pr1\n")
        self.assertEqual(read(os.path.join(wt, "b.txt")), "two\n")
        self.assertEqual(r.json["guards"], [{"name": "migrations", "ok": True, "output": "migrations ok"}])
        self.assertTrue(r.json["landable"])
        # What the manager does next comes from the profile, not from its memory.
        self.assertEqual((r.json["checks"], r.json["merge_method"], r.json["delete_branch"]), ("npm run check", "squash", False))
        # Locked, read from git's own lock file, so no cleanup of worktrees takes it.
        self.assertTrue(os.path.exists(os.path.join(git(wt, "rev-parse", "--absolute-git-dir"), "locked")))

        # The next batch starts again from the main branch: nothing of the last
        # one, or of a crashed run, survives in the tree.
        with open(os.path.join(wt, "leftover.txt"), "w") as fh:
            fh.write("junk\n")
        again = a.run("merge-batch", "6")
        self.assertEqual([p["pr"] for p in again.json["included"]], [6])
        self.assertFalse(os.path.exists(os.path.join(wt, "leftover.txt")))
        self.assertEqual(read(os.path.join(wt, "a.txt")), "one\n")
        self.assertEqual(git(wt, "rev-parse", "HEAD^1"), git(a.repo, "rev-parse", "origin/main"))

    def test_a_red_guard_drops_the_prs_that_touch_what_it_protects_and_guards_the_rest_again(self):
        w, a, _ = merge_world(self)
        r = a.run("merge-batch", "1", "9", "6")
        self.assertEqual(r.status, 0, r)
        self.assertEqual([p["pr"] for p in r.json["included"]], [1, 6])
        nine = next(e for e in r.json["excluded"] if e["pr"] == 9)
        self.assertRegex(nine["why"], "migrations guard is red")
        self.assertRegex(nine["guard"], "duplicate prefix 700")
        self.assertTrue(r.json["guards"][0]["ok"])
        self.assertFalse(os.path.exists(os.path.join(r.json["path"], "db/migrations/700_x.sql")))
        self.assertTrue(r.json["landable"])

        # Red with no such PR in the batch: the main branch itself is red, so nothing lands.
        red = a.run("merge-batch", "1", GUARD_ALWAYS_RED="1")
        self.assertEqual([p["pr"] for p in red.json["included"]], [1])
        self.assertFalse(red.json["guards"][0]["ok"])
        self.assertFalse(red.json["landable"])

    def test_a_guard_that_cannot_run_is_red(self):
        w, a, _ = merge_world(self, **{"code_home.merge.guards": [
            {"name": "licences", "command": "no-such-tool --check", "paths": ["vendor/"]}]})
        r = a.run("merge-batch", "6")
        self.assertEqual((r.json["guards"][0]["ok"], r.json["landable"]), (False, False))

    def test_the_prepare_command_runs_in_the_tree_with_both_places_filled_in(self):
        w, a, _ = merge_world(self, **{"code_home.merge.prepare_command": "echo tree={tree} checkout={checkout} > prepared.txt",
                                       "code_home.checks.command": "{checkout}/scripts/check.sh --all"})
        r = a.run("merge-batch", "6")
        self.assertTrue(r.json["prepare"]["ok"], r)
        self.assertEqual(read(os.path.join(r.json["path"], "prepared.txt")).strip(),
                         "tree=%s checkout=%s" % (r.json["path"], a.repo))
        self.assertEqual(r.json["checks"], "%s/scripts/check.sh --all" % a.repo)

    def test_never_resets_the_main_checkout_or_a_worktree_zuuba_did_not_create(self):
        w, a, _ = merge_world(self, **{"code_home.merge.batch_worktree": "."})
        with open(os.path.join(a.repo, "precious.txt"), "w") as fh:
            fh.write("uncommitted work\n")
        primary = a.run("merge-batch", "1")
        self.assertEqual(primary.status, 1)
        self.assertRegex(primary.json["error"], "main checkout")

        w.push_profile(**{"code_home.merge.batch_worktree": "others/theirs"})
        git(a.repo, "fetch", "-q", "origin", "main")
        other = os.path.join(a.repo, "others", "theirs")
        git(a.repo, "worktree", "add", "-q", "--detach", other, "HEAD")
        with open(os.path.join(other, "precious.txt"), "w") as fh:
            fh.write("their work\n")
        theirs = a.run("merge-batch", "1")
        self.assertEqual(theirs.status, 1)
        self.assertRegex(theirs.json["error"], "did not create")

        w.push_profile(**{"code_home.merge.batch_worktree": "others/stray"})
        git(a.repo, "fetch", "-q", "origin", "main")
        os.makedirs(os.path.join(a.repo, "others", "stray"))
        loose = a.run("merge-batch", "1")
        self.assertEqual(loose.status, 1)
        self.assertRegex(loose.json["error"], "not a worktree")
        self.assertEqual(read(os.path.join(a.repo, "precious.txt")), "uncommitted work\n")
        self.assertEqual(read(os.path.join(other, "precious.txt")), "their work\n")

    def test_the_worktree_cap_counts_open_worktrees_but_not_the_merge_tree(self):
        w, a, _ = merge_world(self, **{"machines.list.0.max_worktrees": 2})
        a.run("merge-batch", "6")
        git(a.repo, "worktree", "add", "-q", "--detach", os.path.join(a.dir, "wt-a"), "HEAD")
        one = a.run("load")
        self.assertEqual((one.json["worktrees"], one.json["can_dispatch"]), (1, True))
        git(a.repo, "worktree", "add", "-q", "--detach", os.path.join(a.dir, "wt-b"), "HEAD")
        two = a.run("load")
        self.assertFalse(two.json["can_dispatch"])
        self.assertRegex(" ".join(two.json["why_not"]), "2 worktrees open")

    def test_check_pr_is_landable_only_while_the_pr_is_open_and_at_the_head_tested(self):
        sb = sandbox(self)

        def pr(state):
            with open(os.path.join(sb.dir, "pr-8.json"), "w") as fh:
                json.dump({"number": 8, "state": state, "headRefOid": "aaa111"}, fh)
        pr("OPEN")
        self.assertTrue(sb.run("check-pr", "8", "aaa111").json["landable"])
        moved = sb.run("check-pr", "8", "bbb222").json
        self.assertFalse(moved["landable"])
        self.assertRegex(moved["why_not"], "moved")
        pr("MERGED")
        self.assertRegex(sb.run("check-pr", "8", "aaa111").json["why_not"], "MERGED")


class ProfileOnMain(unittest.TestCase):
    def test_the_profile_in_force_is_the_main_branchs_not_what_a_checkout_has_open(self):
        w = World(self)
        a = w.machine("maca")
        k.write_profile(a.repo, k.profile(**{"machines.list.0.max_workers": 1}))   # an uncommitted edit
        r = a.run("load")
        self.assertEqual(r.json["max_workers"], 3)
        self.assertEqual(a.run("profile").json["source"], "main branch")

        w.push_profile(**{"machines.list.0.max_workers": 2})                       # a change that landed
        self.assertEqual(a.run("load").json["max_workers"], 3)                     # not fetched yet
        a.at(T0)                                                                   # one watch pass fetches it
        self.assertEqual(a.run("load").json["max_workers"], 2)

    def test_a_profile_that_lands_broken_is_not_used_and_the_holder_tells_the_user(self):
        w = World(self)
        a = w.machine("maca")
        a.at(T0)
        w.push_profile(**{"reach.channel": "email"})
        a.at(plus(5))                                                              # this pass fetches it
        r = a.at(plus(10))
        self.assertEqual(r.json["action"], "renew", r)                             # the watcher carries on
        after = a.run("load")
        self.assertEqual(after.status, 0, after)
        self.assertRegex(after.json["profile_problem"], "main branch is not valid.*reach.channel")
        self.assertEqual(a.state()["profile_problem_told"], after.json["profile_problem"])

    def test_a_new_budget_is_saved_to_the_main_branch_and_reaches_every_machine(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        with open(os.path.join(a.repo, "wip.txt"), "w") as fh:
            fh.write("someone's uncommitted work\n")
        head = git(a.repo, "rev-parse", "HEAD")
        r = a.run("budget", "--set-day", "300", "--set-worker-warn", "45.5")
        self.assertEqual(r.status, 0, r)
        self.assertEqual((r.json["day_budget_m"], r.json["worker_warn_m"]), (300, 45.5))
        # On origin's main branch, by Zuuba, saying what changed.
        log = subprocess.run(["git", "--git-dir", w.origin, "log", "-1", "--format=%an|%s", "main"],
                             capture_output=True, text=True).stdout.strip()
        self.assertEqual(log, "Zuuba|zuuba: daily AI budget 250 -> 300, per-worker warning 40 -> 45.5 (the user's order)")
        saved = json.loads(subprocess.run(["git", "--git-dir", w.origin, "show", "main:.zuuba/profile.json"],
                                          capture_output=True, text=True).stdout)
        self.assertEqual(saved["budget"]["ai"]["day"], 300)
        self.assertEqual(saved["reach"], k.profile()["reach"])                     # nothing else moved
        # Nothing in the checkout was touched.
        self.assertEqual(git(a.repo, "rev-parse", "HEAD"), head)
        self.assertEqual(git(a.repo, "status", "--porcelain"), "?? wip.txt")
        # The other machine has it after one watch pass.
        self.assertEqual(b.run("budget").json["day_budget_m"], 250)
        b.at(T0)
        self.assertEqual(b.run("budget").json["day_budget_m"], 300)
        # Saying the same again changes nothing.
        before = subprocess.run(["git", "--git-dir", w.origin, "rev-parse", "main"], capture_output=True, text=True).stdout
        a.run("budget", "--set-day", "300")
        self.assertEqual(subprocess.run(["git", "--git-dir", w.origin, "rev-parse", "main"], capture_output=True, text=True).stdout, before)

    def test_a_change_that_would_break_the_profile_or_that_main_refuses_is_not_saved(self):
        w = World(self)
        a = w.machine("maca")
        tip = subprocess.run(["git", "--git-dir", w.origin, "rev-parse", "main"], capture_output=True, text=True).stdout
        r = a.run("budget", "--set-day", "50")                                     # under the per-worker cap of 100
        self.assertEqual((r.json["ok"], r.json["saved"]), (False, False))
        self.assertRegex(r.json["error"], "would leave the profile not valid.*worker_cap")

        hook = os.path.join(w.origin, "hooks", "pre-receive")
        k.write_stub(hook, "#!/bin/sh\nwhile read old new ref; do [ \"$ref\" = refs/heads/main ] && "
                           "{ echo 'protected branch' >&2; exit 1; }; done\nexit 0\n")
        refused = a.run("budget", "--set-day", "300")
        self.assertFalse(refused.json["ok"])
        self.assertRegex(refused.json["error"], "did not take the change.*pull request")
        self.assertEqual(subprocess.run(["git", "--git-dir", w.origin, "rev-parse", "main"], capture_output=True, text=True).stdout, tip)
        self.assertEqual(a.run("budget").json["day_budget_m"], 250)
        # Refused, and the code host cannot then be asked: never said not taken, since it may have been.
        k.write_stub(os.path.join(a.bin, "git"), "#!/bin/sh\ncase \" $* \" in *\" ls-remote \"*) exit 128;; esac\n"
                                                 "exec \"%s\" \"$@\"\n" % shutil.which("git"))
        unsure = a.run("budget", "--set-day", "300")
        self.assertFalse(unsure.json["ok"])
        self.assertRegex(unsure.json["error"], "could not be asked whether the main branch took it")


class Shared(unittest.TestCase):
    def test_a_power_climbs_one_level_per_run_of_clean_runs_never_past_its_ceiling(self):
        w = World(self, **{"release.powers.deploy": "alone", "release.clean_runs_per_step": 2})
        a = w.machine("maca")
        first = a.run("power", "status").json
        self.assertEqual(first["powers"]["deploy"], {"level": "propose", "ceiling": "alone", "clean_runs": 0, "runs_to_next": 2})
        self.assertEqual(first["heads_up_minutes"], 15)
        levels = [a.run("power", "clean", "deploy").json["powers"]["deploy"]["level"] for _ in range(5)]
        self.assertEqual(levels, ["propose", "heads_up", "heads_up", "alone", "alone"])
        # A power whose ceiling is propose never climbs, however clean its runs.
        for _ in range(3):
            rollback = a.run("power", "clean", "rollback").json["powers"]["rollback"]
        self.assertEqual((rollback["level"], rollback["runs_to_next"]), ("propose", None))

    def test_what_was_earned_follows_the_manager_to_another_machine(self):
        w = World(self)
        a, b = w.machine("maca"), w.machine("macb")
        for _ in range(3):
            a.run("power", "clean", "deploy")
        a.run("hold", "on", "releases")
        seen = b.run("power", "status").json
        self.assertEqual(seen["powers"]["deploy"]["level"], "heads_up")
        self.assertEqual(seen["holds"], {"dispatch": False, "releases": True})
        self.assertEqual(b.run("hold", "off", "releases").json["holds"]["releases"], False)
        self.assertEqual(a.run("hold", "status").json["holds"]["releases"], False)

    def test_a_level_is_set_on_the_users_word_within_the_ceiling(self):
        w = World(self)
        a = w.machine("maca")
        self.assertEqual(a.run("power", "set", "deploy", "heads_up").json["powers"]["deploy"]["level"], "heads_up")
        over = a.run("power", "set", "deploy", "alone").json
        self.assertFalse(over["ok"])
        self.assertRegex(over["error"], "no further than heads_up")
        back = a.run("power", "set", "deploy", "propose").json["powers"]["deploy"]
        self.assertEqual((back["level"], back["clean_runs"]), ("propose", 0))
        self.assertEqual(a.run("power", "clean", "launch-rockets").status, 2)
        self.assertEqual(a.run("power", "set", "deploy", "sometimes").status, 2)
        self.assertEqual(a.run("hold", "on", "everything").status, 2)

    def test_a_ceiling_lowered_in_the_profile_takes_effect_at_once(self):
        w = World(self)
        a = w.machine("maca")
        a.run("power", "set", "deploy", "heads_up")
        w.push_profile(**{"release.powers.deploy": "propose"})
        git(a.repo, "fetch", "-q", "origin", "main")
        self.assertEqual(a.run("power", "status").json["powers"]["deploy"]["level"], "propose")

    def test_with_the_code_host_out_of_reach_nothing_is_guessed(self):
        w = World(self)
        a = w.machine("maca")
        git(a.repo, "remote", "set-url", "origin", os.path.join(w.root, "gone.git"))
        r = a.run("power", "status")
        self.assertEqual(r.status, 1)
        self.assertRegex(r.json["error"], "cannot reach origin")


if __name__ == "__main__":
    unittest.main()
