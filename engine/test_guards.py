"""The guards where they run: from git's own hooks, from the code host's
runners, and from the thin layer one AI tool adds on top.

git's hooks (guards/git-hooks/) are run for real, by git, in a project that
has them installed: a commit that says nothing is refused, work that needs a
reviewer does not go straight to the main branch, and a hook that cannot ask
Zuuba lets the commit through. The AI tool's wrappers are fed the JSON that
tool's documentation says a hook receives, and must only pass the question on
to a guard. guards/README.md must list every guard.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import datetime as dt
import fcntl
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as k  # noqa: E402
import testkit_prose as prose  # noqa: E402
import zuuba  # noqa: E402
from test_review import BIG, change, gh_calls  # noqa: E402
from testkit import World, git, sandbox  # noqa: E402

GUARDS = os.path.join(k.ROOT, "guards")
HOOKS = os.path.join(GUARDS, "git-hooks")
TOOL_HOOKS = os.path.join(k.ROOT, "drivers", "claude-code", "hooks")
# Settings the guards read with a default of their own until the profile format has them.
PROPOSED = set()


def run_git(box, cwd, *args, stdin=None):
    """git as a person at that machine would run it, hooks and all."""
    return subprocess.run(["git"] + list(args), cwd=cwd, env=box.env, input=stdin, capture_output=True, text=True)


def write(tree, name, lines):
    path = os.path.join(tree, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write("".join("line %d of %s\n" % (i, name) for i in range(lines)))
    git(tree, "add", name)


def project(case, **changes):
    """A project with Zuuba's git hooks installed, as a person would have it."""
    w = World(case, **changes)
    a = w.machine("maca")
    git(a.repo, "config", "core.hooksPath", HOOKS)
    return w, a


def cleanup_done(box):
    """Wait for a cleanup started in the background: first for it to begin,
    then for it to let go of its lock."""
    stamp = os.path.join(box.home, "worktrees-clean.json")
    deadline = time.monotonic() + 30
    while not os.path.exists(stamp):
        assert time.monotonic() < deadline, "the cleanup never ran"
        time.sleep(0.1)
    with open(os.path.join(box.home, "worktrees.lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
    time.sleep(0.3)   # the process itself, after its last write
    with open(stamp) as fh:
        return fh.read()


def commits(tree):
    return int(git(tree, "rev-list", "--count", "HEAD"))


class CommitSubject(unittest.TestCase):
    def test_a_subject_that_says_nothing_is_refused_on_a_commit_big_enough_to_need_one(self):
        w, a = project(self)
        before = commits(a.repo)
        write(a.repo, "src/cart.py", 51)
        for subject in ("fix", "WIP", "Multiple fixes.", "fix: stuff", "updates and tweaks"):
            r = run_git(a, a.repo, "commit", "-q", "-m", subject)
            self.assertNotEqual(r.returncode, 0, subject)
            self.assertRegex(r.stderr, 'zuuba: the subject "%s" does not say what this commit changes '
                                       r'\(51 lines in 1 files\)' % re.escape(subject))
        self.assertEqual(commits(a.repo), before)
        # The way out is always there: say what changed.
        ok = run_git(a, a.repo, "commit", "-q", "-m", "fix(cart): total ignored the discount")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(ok.stderr, "")
        self.assertEqual(commits(a.repo), before + 1)

    def test_a_small_commit_may_be_called_anything_and_many_files_make_one_big(self):
        w, a = project(self)
        write(a.repo, "src/cart.py", 50)
        self.assertEqual(run_git(a, a.repo, "commit", "-q", "-m", "wip").returncode, 0)
        for name in "abcd":
            write(a.repo, "src/%s.py" % name, 1)
        self.assertNotEqual(run_git(a, a.repo, "commit", "-q", "-m", "wip").returncode, 0)   # four files
        git(a.repo, "reset", "-q", "src/d.py")
        self.assertEqual(run_git(a, a.repo, "commit", "-q", "-m", "wip").returncode, 0)      # three

    def test_what_is_measured_is_what_this_commit_takes_in_whichever_tree_it_is_made(self):
        w, a = project(self)
        write(a.repo, "src/cart.py", 5)
        git(a.repo, "commit", "-q", "--no-verify", "-m", "cart")
        with open(os.path.join(a.repo, "src", "cart.py"), "a") as fh:
            fh.write("more\n" * 60)
        # Nothing is staged: `commit -a` commits from an index of its own, and that is the one read.
        self.assertNotEqual(run_git(a, a.repo, "commit", "-q", "-a", "-m", "changes").returncode, 0)
        self.assertEqual(run_git(a, a.repo, "commit", "-q", "-a", "-m", "cart: sixty more lines").returncode, 0)

        wt = os.path.join(a.dir, "wt")
        git(a.repo, "worktree", "add", "-q", "-b", "feature", wt, "HEAD")
        write(wt, "src/deep/new.py", 80)
        refused = run_git(a, os.path.join(wt, "src", "deep"), "commit", "-q", "-m", "stuff")
        self.assertNotEqual(refused.returncode, 0)
        self.assertRegex(refused.stderr, "80 lines in 1 files")
        self.assertEqual(run_git(a, wt, "commit", "-q", "-m", "deep: the new module").returncode, 0)

    def test_a_subject_git_writes_itself_passes_however_big_the_commit(self):
        # A merge, a revert or a fixup names the commit it acts on, even when that commit's own subject was "fix".
        w, a = project(self)
        for n, subject in enumerate(('Revert "fix"', "Merge branch 'fix' into main", "fixup! fix", "squash! wip")):
            write(a.repo, "src/cart%d.py" % n, 200)
            r = run_git(a, a.repo, "commit", "-q", "-m", subject)
            self.assertEqual(r.returncode, 0, subject + r.stderr)

    def test_the_hook_lets_a_commit_through_when_zuuba_cannot_answer(self):
        w, a = project(self)
        plain = os.path.join(a.dir, "not-zuubas")              # a repository with no profile at all
        os.makedirs(plain)
        git(plain, "init", "-q")
        git(plain, "config", "core.hooksPath", HOOKS)
        write(plain, "big.py", 500)
        env = dict(a.env, HOME=a.dir)                           # no state folder named: it would be under HOME
        env.pop("ZUUBA_HOME")
        r = subprocess.run(["git", "commit", "-q", "-m", "wip"], cwd=plain, env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        # Asked directly, the guard says it could not answer: that is exit 1, never the 3 of a refusal.
        msg = os.path.join(a.dir, "msg")
        with open(msg, "w") as fh:
            fh.write("wip\n")
        direct = subprocess.run([sys.executable, k.ZUUBA, "guard", "commit-subject", msg], cwd=plain, env=env,
                                capture_output=True, text=True)
        self.assertEqual(direct.returncode, 1)


class PushToMain(unittest.TestCase):
    def push(self, a, *refspec):
        return run_git(a, a.repo, "push", "-q", "origin", *(refspec or ("main",)))

    def commit(self, a, name, lines, subject=None, body=None):
        write(a.repo, name, lines)
        message = ["-m", subject or "%s: add it" % name] + (["-m", body] if body else [])
        git(a.repo, "commit", "-q", "--no-verify", *message)

    def test_work_that_needs_a_reviewer_of_its_own_does_not_go_straight_to_the_main_branch(self):
        w, a = project(self)
        self.commit(a, "src/cart.py", 301)
        r = self.push(a)
        self.assertNotEqual(r.returncode, 0)
        self.assertRegex(r.stderr, r"zuuba: this push puts work straight onto main that needs a reviewer of its own "
                                   r"\(301 lines of code, more than 300\)\. Put it on a branch and open a change")
        self.assertEqual(git(a.repo, "rev-parse", "origin/main"), git(w.seed, "rev-parse", "HEAD"))   # nothing landed
        # The same commits on a branch are what the guard asks for: a new branch, or one already there.
        self.assertEqual(self.push(a, "origin/main:refs/heads/feature").returncode, 0)
        self.assertEqual(self.push(a, "main:refs/heads/feature").returncode, 0)

    def test_a_small_edit_goes_through_and_so_does_any_amount_of_what_is_not_code(self):
        w, a = project(self)
        self.commit(a, "src/cart.py", 300)
        self.commit(a, "docs/handbook.md", 5000)
        r = self.push(a)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_sizes_and_the_risk_paths_are_the_projects_own(self):
        w, a = project(self)
        self.commit(a, "src/auth/session.py", 1)               # one line, on a risk path
        r = self.push(a)
        self.assertNotEqual(r.returncode, 0)
        self.assertRegex(r.stderr, "touches src/auth/session.py, a risk path")
        git(a.repo, "reset", "-q", "--hard", "origin/main")
        for name in "abcd":                                    # four small code files
            self.commit(a, "src/%s.py" % name, 1)
        self.assertRegex(self.push(a).stderr, "4 code files")
        git(a.repo, "reset", "-q", "--hard", "origin/main")
        w.push_profile(**{"code_home.review.own_reviewer_from_files": 9})
        # (Pulled with the hooks off: the cleanup a pull starts is another test's.)
        self.assertEqual(run_git(a, a.repo, "-c", "core.hooksPath=/dev/null", "pull", "-q", "origin", "main").returncode, 0)
        for name in "abcd":
            self.commit(a, "src/%s.py" % name, 1)
        self.assertEqual(self.push(a).returncode, 0)

    def test_the_users_word_to_push_it_as_it_is_goes_in_a_commit_message_where_it_stays(self):
        w, a = project(self)
        self.commit(a, "src/cart.py", 400, body="Direct push because: the user asked for the generated client as one commit")
        r = self.push(a)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.commit(a, "src/more.py", 400, body="Direct push because:")   # no reason given is no reason
        self.assertNotEqual(self.push(a).returncode, 0)

    def test_a_push_that_repeats_the_last_subject_is_let_through_with_a_word(self):
        w, a = project(self)
        self.commit(a, "src/a.py", 1, subject="cart: round the total")
        self.assertEqual(self.push(a).returncode, 0)
        self.commit(a, "src/b.py", 1, subject="cart: round the total")
        r = self.push(a)
        self.assertEqual(r.returncode, 0)
        self.assertRegex(r.stderr, 'same subject as the one before it \\("cart: round the total"\\)')

    def test_zuubas_own_saves_to_the_main_branch_and_to_its_shared_state_pass_the_hook(self):
        w, a = project(self)
        saved = a.run("budget", "--set-day", "300")
        self.assertEqual((saved.status, saved.json["day_budget_m"]), (0, 300), saved)
        self.assertTrue(a.run("hold", "on", "releases").json["holds"]["releases"])


class AfterAPull(unittest.TestCase):
    def test_the_cleanup_is_started_in_the_background_and_not_again_within_the_hour(self):
        w, a = project(self)
        stamp = os.path.join(a.home, "worktrees-clean.json")
        t0 = time.monotonic()
        r = subprocess.run([os.path.join(HOOKS, "post-merge"), "0"], cwd=a.repo, env=a.env, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertLess(time.monotonic() - t0, 2, "the pull waited for the cleanup")
        first = cleanup_done(a)
        subprocess.run([os.path.join(HOOKS, "post-merge"), "0"], cwd=a.repo, env=a.env)
        time.sleep(5)
        with open(stamp) as fh:
            self.assertEqual(fh.read(), first)


@unittest.skipIf(shutil.which("lsof") is None, "lsof is not installed")
class FromInsideAHook(unittest.TestCase):
    def test_what_git_sets_for_a_hook_does_not_make_the_engine_judge_one_tree_by_anothers_files(self):
        # git runs a hook with its own tree pinned in the environment. The
        # cleanup looks at every tree, each by its own index and files.
        w, a = project(self)
        landed = os.path.join(a.dir, "landed")
        git(a.repo, "worktree", "add", "-q", "--detach", landed, "origin/main")
        busy = os.path.join(a.dir, "busy")
        git(a.repo, "worktree", "add", "-q", "-b", "feature", busy, "origin/main")
        write(busy, "src/only-here.py", 3)
        git(busy, "commit", "-q", "--no-verify", "-m", "feature: start")
        admin = git(busy, "rev-parse", "--absolute-git-dir")
        later = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=4)).isoformat()
        r = a.run("worktrees", "clean", ZUUBA_TEST_NOW=later, GIT_DIR=admin, GIT_INDEX_FILE=os.path.join(admin, "index"))
        self.assertEqual([i["worktree"] for i in r.json["removed"]], [landed], r)
        self.assertTrue(os.path.isdir(busy))


class ToolLayer(unittest.TestCase):
    """drivers/claude-code/hooks: what that tool's documentation says a hook
    receives goes in; what it says a hook may answer comes out."""

    def hook(self, box, command, cwd=None, **env):
        event = {"session_id": "s1", "transcript_path": "/dev/null", "cwd": cwd or box.repo, "permission_mode": "default",
                 "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": "toolu_1",
                 "tool_input": {"command": command, "description": "x", "timeout": 120000, "run_in_background": False}}
        env = {name: value for name, value in dict(box.env, **env).items() if value is not None}
        p = subprocess.run([sys.executable, os.path.join(TOOL_HOOKS, "change_guard.py")], input=json.dumps(event),
                           cwd=box.dir, env=env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)    # the decision is in the JSON, as documented
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else None

    def test_a_merge_the_guard_refuses_is_denied_with_the_guards_own_reason(self):
        sb = sandbox(self)
        change(sb, 7, BIG)
        for command in ("gh pr merge 7 --squash", "cd %s && CI=1 gh pr merge --squash 7" % sb.repo,
                        "git fetch -q; gh pr merge https://host.example/o/r/pull/7 --squash"):
            answer = self.hook(sb, command, cwd=sb.dir if command.startswith("cd") else None)
            self.assertEqual((answer["hookEventName"], answer["permissionDecision"]), ("PreToolUse", "deny"), command)
            self.assertRegex(answer["permissionDecisionReason"],
                             "needs a reviewer of its own .301 lines of code, more than 300.*"
                             "zuuba review record 7.*Only the user can waive")
        sb.run("review", "record", "7")
        self.assertIsNone(self.hook(sb, "gh pr merge 7 --squash"))      # nothing to say: the tool carries on

    def test_a_merge_with_no_change_named_is_the_current_branchs(self):
        sb = sandbox(self)
        change(sb, "current", BIG, number=31)
        change(sb, 31, BIG, number=31)
        self.assertRegex(self.hook(sb, "gh pr merge --squash --body 'done 12'")["permissionDecisionReason"],
                         "zuuba review record 31")

    def test_only_a_command_that_runs_the_merge_is_looked_at(self):
        sb = sandbox(self)
        change(sb, 7, BIG)
        for command in ('git commit -m "then run gh pr merge 7"', "cat <<EOF > plan.txt\ngh pr merge 7\nEOF",
                        "echo 'gh pr merge 7'", "gh pr view 7", "gh pr merger 7", "ls",
                        "gh pr merge 7 -R someone/else"):
            self.assertIsNone(self.hook(sb, command), command)
        self.assertEqual(gh_calls(sb) if os.path.exists(os.path.join(sb.dir, "gh.log")) else [], [])

    def test_it_fails_open_whenever_the_guard_has_no_answer(self):
        sb = sandbox(self)
        change(sb, 7, BIG)
        self.assertIsNone(self.hook(sb, "gh pr merge 7", STUB_GH_DOWN="1"))          # the code host is out of reach
        self.assertIsNone(self.hook(sb, "gh pr merge 99"))                           # no such change
        # A session in some other project on the machine: nothing there says it is Zuuba's.
        self.assertIsNone(self.hook(sb, "gh pr merge 7", cwd=os.path.dirname(sb.dir), ZUUBA_HOME=None, HOME=sb.dir))
        raw = subprocess.run([sys.executable, os.path.join(TOOL_HOOKS, "change_guard.py")], input="not json",
                             env=sb.env, capture_output=True, text=True)
        self.assertEqual((raw.returncode, raw.stdout), (0, ""))

    def test_opening_a_large_change_gets_a_note_and_is_never_denied(self):
        w = World(self)
        a = w.machine("maca")
        git(a.repo, "checkout", "-q", "-b", "feature")
        write(a.repo, "src/cart.py", 1600)
        git(a.repo, "commit", "-q", "-m", "cart")
        answer = self.hook(a, "git push -u origin feature && gh pr create --fill")
        self.assertNotIn("permissionDecision", answer)
        self.assertRegex(answer["additionalContext"], "1600 lines of code is a large change.*One change because")
        self.assertIn("never split finished work", answer["additionalContext"])
        # Measured where the command will run: a `cd` in front of it is followed.
        self.assertIn("additionalContext", self.hook(a, "cd %s && gh pr create --fill" % a.repo, cwd=a.dir) or {})
        self.assertIsNone(self.hook(a, "gh pr create --fill", cwd=a.dir))    # not inside any tree: nothing to measure
        git(a.repo, "reset", "-q", "--hard", "HEAD~1")
        write(a.repo, "src/cart.py", 10)
        git(a.repo, "commit", "-q", "-m", "cart")
        self.assertIsNone(self.hook(a, "gh pr create --fill"))

    def test_a_large_change_that_may_merge_still_carries_the_guards_note(self):
        sb = sandbox(self)
        change(sb, 7, [("src/cart.py", 1200, 0)])
        sb.run("review", "record", "7")
        answer = self.hook(sb, "gh pr merge 7")
        self.assertNotIn("permissionDecision", answer)
        self.assertRegex(answer["additionalContext"], "1200 lines of code is a large change.*lands as one change")
        self.assertNotIn("several", answer["additionalContext"])

    def test_a_new_session_starts_the_cleanup_without_waiting_or_printing(self):
        w = World(self)
        a = w.machine("maca")
        event = {"session_id": "s1", "hook_event_name": "SessionStart", "source": "startup", "cwd": a.repo}
        p = subprocess.run([sys.executable, os.path.join(TOOL_HOOKS, "session_start.py")], input=json.dumps(event),
                           cwd=a.repo, env=a.env, capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
        cleanup_done(a)

    def test_the_settings_to_copy_wire_every_wrapper_and_nothing_else(self):
        with open(os.path.join(TOOL_HOOKS, "settings.json")) as fh:
            settings = json.load(fh)
        wired = set()
        for event, groups in settings["hooks"].items():
            self.assertIn(event, ("PreToolUse", "SessionStart", "Stop"))
            for group in groups:
                for hook in group["hooks"]:
                    self.assertEqual(hook["type"], "command")
                    m = re.fullmatch(r'"/path/to/zuuba/drivers/claude-code/hooks/([a-z_]+\.py)"', hook["command"])
                    self.assertTrue(m, hook["command"])
                    wired.add(m.group(1))
        shipped = {os.path.basename(p) for p in glob.glob(os.path.join(TOOL_HOOKS, "*.py"))}
        self.assertEqual(wired, shipped)
        readme = prose.read(os.path.join(TOOL_HOOKS, "README.md"))
        for name in shipped:
            self.assertTrue(os.access(os.path.join(TOOL_HOOKS, name), os.X_OK), name)
            self.assertIn("`%s`" % name, readme)

    def test_a_wrapper_holds_no_rule_it_only_asks_a_guard(self):
        # Standing alone like a driver: nothing of the engine's imported, no size, no path, no setting.
        mine = {os.path.basename(p)[:-3] for p in glob.glob(os.path.join(k.ENGINE, "*.py"))}
        for path in glob.glob(os.path.join(TOOL_HOOKS, "*.py")):
            source = prose.read(path)
            self.assertFalse(re.findall(r"(?m)^(?:import|from) (%s)\b" % "|".join(sorted(mine)), source), path)
            self.assertIn('"zuuba"', source)
            self.assertIsNone(re.search(r"code_home|own_reviewer|risk_paths|_lines\b", source), path)


class Shipped(unittest.TestCase):
    def test_the_guards_page_lists_every_guard_and_names_only_what_exists(self):
        readme = os.path.join(GUARDS, "README.md")
        text = prose.read(readme)
        seen = prose.check_commands(self, [readme])
        self.assertLessEqual({"checks", "review", "worktrees", "guard", "check-pr"}, seen)
        for hook in os.listdir(HOOKS):
            self.assertIn("`guards/git-hooks/%s`" % hook, text)
        for name in os.listdir(os.path.join(GUARDS, "ci")):
            self.assertIn("`guards/ci/%s`" % name, text)
        for name in glob.glob(os.path.join(TOOL_HOOKS, "*.py")):
            self.assertIn("`%s`" % os.path.basename(name), text)
        # Every guard says what it refuses, where it runs, how it fails and how the user overrides it.
        table = [line for line in text.splitlines() if line.startswith("| **")]
        self.assertGreaterEqual(len(table), 6)
        for row in table:
            self.assertEqual(row.count("|"), 6, row)
        for span in prose.spans(text):
            if re.match(r"^[a-z_]+(\.[a-z_]+)+$", span) and not span.endswith((".md", ".py", ".json", ".sh", ".yml")):
                self.assertTrue(prose.in_schema(span) or span in PROPOSED,
                                "guards/README.md names `%s`, which is neither in the profile format nor proposed" % span)
        prose.check_keys(self, [readme])

    def test_the_guards_page_names_no_ai_tool_except_where_it_points_at_that_tools_layer(self):
        for n, line in enumerate(prose.read(os.path.join(GUARDS, "README.md")).splitlines(), 1):
            if "drivers/claude-code/hooks" in line:
                continue
            self.assertIsNone(prose.THEIRS.search(line), "guards/README.md:%d: %s" % (n, line))
            self.assertIsNone(prose.TOOL_NAMES.search(line), "guards/README.md:%d: %s" % (n, line))

    def test_what_the_guards_propose_for_the_profile_is_read_with_a_default_until_the_format_has_it(self):
        # When the format gains one of these, take it out of PROPOSED: the default in the code is then dead.
        for name in PROPOSED:
            self.assertFalse(prose.in_schema(name), "%s is in the profile format now" % name)

    def test_every_guard_command_is_in_the_engines_own_list_of_commands(self):
        header = zuuba.__doc__
        for command in ("checks before-review|merge|release", "review size", "review needs", "review record",
                        "review check", "worktrees clean", "guard commit-subject"):
            self.assertIn(command, header)
        # Prose is checked against these definitions now, not against a promise.
        self.assertEqual(prose.PROMISED, {})
        self.assertLessEqual({"checks", "review", "worktrees"}, set(prose.SUBCOMMANDS))

    def test_the_check_for_the_code_hosts_runners_asks_the_guard_and_can_only_read(self):
        text = prose.read(os.path.join(GUARDS, "ci", "zuuba-review.yml"))
        self.assertRegex(text, r'run: python3 \.zuuba-engine/bin/zuuba review check "\$PR"')
        self.assertRegex(text, r"(?m)^permissions:\n  contents: read\n  pull-requests: read\n")
        self.assertNotIn("write", text.split("permissions:")[1].split("jobs:")[0])
        self.assertRegex(text, r"(?m)^  pull_request:\n")
        self.assertRegex(text, r"(?m)^  pull_request_review:\n")
        # The rules come from the main branch, never from the change being judged.
        self.assertIn("ref: ${{ github.event.pull_request.base.ref }}", text)
        self.assertNotIn("head.sha", text)


if __name__ == "__main__":
    unittest.main()
