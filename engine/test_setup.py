"""Setup: what the engine reads for a proposed profile, and how one is checked.

The contract: `setup read` works before a project has a profile, answers only
what it read, says where each answer was read, and changes nothing; every
setting it names is one the profile format has; `setup check` accepts only a
whole valid profile, leaves the file in the layout the engine itself writes,
lists what the profile points at that the tree does not hold, refuses anything
else with exit 3 and the file untouched; and neither puts anything in force.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import context  # noqa: E402
import testkit as k  # noqa: E402
import testkit_prose as prose  # noqa: E402
from test_up import snapshot, stand_ins, touch  # noqa: E402
from testkit import World, git  # noqa: E402


def project(case, files=("README.md",), origin="git@github.com:example-founder/paperboat.git", commit=True):
    """A project with no profile: a checkout whose origin is on the code host
    (by its address only; nothing is fetched)."""
    d = k.tmp(case, "zuuba-setup-")
    repo = os.path.join(d, "paperboat")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "symbolic-ref", "HEAD", "refs/heads/trunk")
    for name in files:
        os.makedirs(os.path.dirname(os.path.join(repo, name)) or repo, exist_ok=True)
        with open(os.path.join(repo, name), "w") as fh:
            fh.write("x\n")
    if commit:
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "first")
    if origin:
        git(repo, "remote", "add", "origin", origin)
    return stand_ins(k.Box(d, repo, "desk"))


def found(result):
    return {f["setting"]: f for f in result.json["found"]}


def hints(result):
    return {h["setting"]: h["hint"] for h in result.json["hints"]}


def proposed(case, result, **asked):
    """A whole profile put together the way the playbook does: Zuuba's
    defaults, then what was read, then what only the user could say."""
    profile = json.loads(json.dumps(result.json["defaults"]))
    answers = {f["setting"]: f["value"] for f in result.json["found"]}
    answers.update(asked)
    for setting, value in answers.items():
        node, parts = profile, setting.split(".")
        for i, part in enumerate(parts[:-1]):
            node = node.setdefault(part, {})
            if isinstance(node, list):
                node = node[0]
        node[parts[-1]] = value
    return profile


class Read(unittest.TestCase):
    def test_it_reads_the_code_home_from_git_and_the_code_host_and_says_where_each_answer_came_from(self):
        a = project(self)
        touch(a, "repository.json", json.dumps({"default_branch": "trunk", "allow_squash_merge": True,
                                                "allow_merge_commit": False, "allow_rebase_merge": False,
                                                "delete_branch_on_merge": True}))
        r = a.run("setup", "read")
        self.assertEqual(r.status, 0, r)
        f = found(r)
        self.assertEqual({s: f[s]["value"] for s in ("code_home.host", "code_home.repository", "code_home.main_branch",
                                                     "code_home.merge.method", "code_home.merge.delete_branch",
                                                     "project.name", "project.slug")},
                         {"code_home.host": "github", "code_home.repository": "example-founder/paperboat",
                          "code_home.main_branch": "trunk", "code_home.merge.method": "squash",
                          "code_home.merge.delete_branch": True, "project.name": "paperboat", "project.slug": "paperboat"})
        self.assertEqual(f["code_home.repository"]["from"], "git: the address of origin")
        self.assertEqual(f["code_home.main_branch"]["from"], "the code host: the repository's default branch")
        self.assertRegex(f["code_home.merge.method"]["from"], "the code host: the only way it lets a change merge")
        self.assertTrue(all(x["from"] for x in r.json["found"]))
        # Every setting it names is one the format has.
        for setting in list(f) + list(hints(r)):
            self.assertTrue(prose.in_schema(setting), setting)

    def test_an_address_is_read_in_each_form_git_writes_and_one_that_is_elsewhere_is_not_claimed(self):
        for address in ("https://github.com/example-founder/paperboat.git", "https://github.com/example-founder/paperboat",
                        "ssh://git@github.com/example-founder/paperboat.git", "git@github.com:example-founder/paperboat"):
            a = project(self, origin=address)
            self.assertEqual(found(a.run("setup", "read"))["code_home.repository"]["value"], "example-founder/paperboat", address)
        for address in ("git@code.example.org:example-founder/paperboat.git", "/srv/git/paperboat.git"):
            r = project(self, origin=address).run("setup", "read")
            self.assertNotIn("code_home.repository", found(r))
            self.assertRegex(hints(r)["code_home.repository"], "not on a code host Zuuba works with")
        self.assertRegex(hints(project(self, origin=None).run("setup", "read"))["code_home.repository"], "no origin yet")

    def test_what_the_code_host_does_not_say_is_a_hint_never_a_guess(self):
        a = project(self)                                       # the code host does not answer at all
        r = a.run("setup", "read")
        self.assertRegex(hints(r)["code_home.merge"], "the code host could not be asked how changes merge")
        self.assertNotIn("code_home.merge.method", found(r))
        self.assertEqual(found(r)["code_home.main_branch"]["from"],
                         "git: the branch checked out here (origin names no default): confirm")
        touch(a, "repository.json", json.dumps({"default_branch": "trunk", "allow_squash_merge": True,
                                                "allow_merge_commit": True, "allow_rebase_merge": False}))
        r = a.run("setup", "read")
        self.assertNotIn("code_home.merge.method", found(r))
        self.assertRegex(hints(r)["code_home.merge.method"], "allows squash, merge: read how the last changes landed, or ask")
        self.assertNotIn("code_home.merge.delete_branch", found(r))
        touch(a, "repository.json", json.dumps({"default_branch": "trunk"}))   # an account that may only read
        self.assertRegex(hints(a.run("setup", "read"))["code_home.merge.method"], "only to an account that can write")

    def test_the_ai_tool_and_its_models_come_from_its_driver_and_the_instructions_from_the_file_it_reads_first(self):
        driver = context.load_driver("claude-code", "ai_tool")
        a = project(self, files=("AGENTS.md", "docs/guide.md"))
        r = a.run("setup", "read")
        f = found(r)
        self.assertEqual((f["ai_tool.driver"]["value"], f["ai_tool.jobs"]["value"]), ("claude-code", driver.DEFAULT_JOBS))
        self.assertEqual(f["rulebooks.project_instructions"]["value"], "AGENTS.md")
        self.assertEqual(r.json["ai_tools"]["claude-code"]["reads_first"], list(driver.INSTRUCTION_FILES))
        # The names a user may change a job to, beside the proposal.
        self.assertEqual(r.json["ai_tools"]["claude-code"]["models"], list(driver.MODELS))
        self.assertEqual(r.json["ai_tools"]["claude-code"]["efforts"], list(driver.EFFORTS))
        both = project(self, files=("AGENTS.md", "CLAUDE.md"))
        self.assertEqual(found(both.run("setup", "read"))["rulebooks.project_instructions"]["value"], "CLAUDE.md")
        none = project(self).run("setup", "read")
        self.assertNotIn("rulebooks.project_instructions", found(none))
        self.assertRegex(hints(none)["rulebooks.project_instructions"], "none of the files this AI tool reads first")
        self.assertEqual(a.run("setup", "read", "--tool", "abacus").status, 2)

    def test_this_machine_is_proposed_as_the_first_machine_and_its_clock_as_the_time_zone(self):
        r = project(self).run("setup", "read")
        f = found(r)
        machine_type = {"darwin": "macos", "linux": "linux"}.get(sys.platform)
        if machine_type:
            self.assertEqual(f["machines.list.type"]["value"], machine_type)
            self.assertRegex(f["machines.list.name"]["value"], "^[a-z0-9][a-z0-9-]{0,39}$")
            self.assertEqual(f["machines.in_charge"]["value"], f["machines.list.name"]["value"])
        else:
            self.assertRegex(hints(r)["machines.list.type"], "no driver for this kind of machine")
        if "reach.timezone" in f:
            self.assertIs(context.profile_check.known_timezone(f["reach.timezone"]["value"]), True)
            self.assertRegex(f["reach.timezone"]["from"], "ask whether it is the user's zone")

    def test_it_says_how_much_of_a_project_is_there_and_whether_a_profile_is_already_in_force(self):
        new = project(self, files=(), commit=False).run("setup", "read")
        self.assertEqual(new.json["project"], {"commits": 0, "files": 0, "read_from": None, "profile": None})
        running = project(self, files=("README.md", "src/app.py", "tests/test_app.py")).run("setup", "read")
        self.assertEqual((running.json["project"]["commits"], running.json["project"]["files"],
                          running.json["project"]["profile"]), (1, 3, None))
        w = World(self)
        a = stand_ins(w.machine("maca", install=False))
        self.assertEqual(a.run("setup", "read").json["project"]["profile"], "main branch")
        w.push_profile(**{"reach.channel": "email"})
        git(a.repo, "fetch", "-q", "origin", "main")
        self.assertEqual(a.run("setup", "read").json["project"]["profile"], "not valid")

    def test_it_hands_over_zuubas_defaults_and_where_its_own_files_are_and_changes_nothing(self):
        a = project(self)
        before = snapshot(a.dir)
        r = a.run("setup", "read")
        self.assertEqual(snapshot(a.dir), before)
        self.assertFalse(os.path.exists(a.home))
        with open(os.path.join(k.ROOT, "profile", "defaults.json")) as fh:
            self.assertEqual(r.json["defaults"], json.load(fh))
        for name, path in r.json["zuuba"].items():
            self.assertTrue(os.path.exists(path), name)
        outside = subprocess.run([sys.executable, k.ZUUBA, "setup", "read"], cwd=k.tmp(self, "zuuba-nowhere-"),
                                 env=dict(a.env, ZUUBA_HOME=""), capture_output=True, text=True)
        self.assertEqual(outside.returncode, 2)

    def test_defaults_what_was_read_and_a_few_answers_make_a_whole_valid_profile(self):
        a = project(self, files=("AGENTS.md",))
        touch(a, "repository.json", json.dumps({"default_branch": "trunk", "allow_squash_merge": True,
                                                "allow_merge_commit": False, "allow_rebase_merge": False}))
        r = a.run("setup", "read")
        profile = proposed(self, r, **{
            "reach.timezone": "Europe/Lisbon", "machines.in_charge": "desk", "machines.list.name": "desk",
            "machines.list.type": "macos", "code_home.checks": {"command": "make check"},
            "monitoring.errors_from": [], "monitoring.usage_from": [],
            "domain.market": "Class booking for small studios.", "domain.competitors": [], "domain.rules": []})
        os.makedirs(os.path.join(a.repo, ".zuuba"))
        with open(os.path.join(a.repo, ".zuuba", "profile.json"), "w") as fh:
            json.dump(profile, fh)
        checked = a.run("setup", "check")
        self.assertEqual((checked.status, checked.json["valid"], checked.json["errors"]), (0, True, []), checked)
        # Nothing was left out for the user to trip over: what is not in the tree is named.
        self.assertEqual(checked.json["not_in_tree"], [])


class Check(unittest.TestCase):
    def tree(self, profile=None, layout=None):
        a = project(self)
        os.makedirs(os.path.join(a.repo, ".zuuba"))
        path = os.path.join(a.repo, ".zuuba", "profile.json")
        with open(path, "w") as fh:
            fh.write(layout if layout is not None else json.dumps(profile if profile is not None else k.profile(), indent=4))
        return a, path

    def test_a_valid_profile_is_left_in_the_layout_the_engine_itself_writes(self):
        a, path = self.tree()
        r = a.run("setup", "check")
        self.assertEqual((r.status, r.json["valid"], r.json["rewritten"], r.json["file"]), (0, True, True, path), r)
        with open(path) as fh:
            text = fh.read()
        self.assertEqual(text, json.dumps(k.profile(), indent=2, ensure_ascii=False) + "\n")
        again = a.run("setup", "check")
        self.assertEqual((again.json["valid"], again.json["rewritten"]), (True, False))
        # It is a proposal still: nothing is in force, and Zuuba keeps no copy of it.
        self.assertEqual((r.json["in_force"], os.path.exists(a.home)), (False, False))
        self.assertRegex(r.json["note"], "nothing is in force until this file is on the project's main branch")

    def test_the_first_change_the_engine_saves_later_is_that_change_and_not_a_reformat(self):
        w = World(self)
        a = w.machine("maca")
        git(w.seed, "pull", "-q", "origin", "main")
        path = os.path.join(w.seed, ".zuuba", "profile.json")
        checked = subprocess.run([sys.executable, k.ZUUBA, "setup", "check"], cwd=w.seed, env=a.env, capture_output=True, text=True)
        self.assertEqual(checked.returncode, 0, checked.stdout)
        git(w.seed, "commit", "-q", "-am", "the profile, as setup leaves it")
        git(w.seed, "push", "-q", "origin", "main")
        self.assertEqual(a.run("budget", "--set-day", "300").status, 0)
        git(w.seed, "pull", "-q", "origin", "main")
        changed = git(w.seed, "show", "--numstat", "--format=", "HEAD").split()
        self.assertEqual(changed, ["1", "1", ".zuuba/profile.json"])

    def test_a_profile_that_is_not_valid_is_refused_with_every_reason_and_left_untouched(self):
        broken = k.change(k.profile(), {"reach.channel": "email", "machines.in_charge": "tower"})
        broken["budgett"] = {}
        a, path = self.tree(broken)
        with open(path) as fh:
            before = fh.read()
        r = a.run("setup", "check")
        self.assertEqual((r.status, r.json["valid"], r.json["rewritten"]), (3, False, False), r)
        self.assertRegex(" ".join(r.json["errors"]), "reach.channel.*budgett: is not a setting Zuuba knows .did you mean budget")
        with open(path) as fh:
            self.assertEqual(fh.read(), before)
        for layout, why in (("{ not json", "is not valid JSON"),
                            ('{"profile_version": 1, "profile_version": 1}', "written twice"),
                            (json.dumps({"profile_version": 1}), "project: is missing")):
            a, path = self.tree(layout=layout)
            r = a.run("setup", "check")
            self.assertEqual(r.status, 3, layout)
            self.assertRegex(" ".join(r.json["errors"]), why)
        self.assertEqual(a.run("setup", "check", os.path.join(a.dir, "nowhere.json")).status, 2)

    def test_stages_in_a_proposed_profile_are_checked_against_their_drivers_not_readiness(self):
        bad = k.change(k.profile(), {"ai_tool.stages": {
            "on": False,
            "plan": {"driver": "codex", "model": "no-such-model", "effort": "high"},
            "build": {
                "driver": "antigravity",
                "model": "gemini-4-neon",
                "effort": "medium",
                "hard": {"driver": "antigravity", "model": "gemini-4-carbon", "effort": "xhigh"},
            },
            "review": {"driver": "claude-code", "model": "opus", "effort": "xhigh"},
        }})
        a, path = self.tree(bad)
        with open(path) as fh:
            before = fh.read()
        r = a.run("setup", "check")
        self.assertEqual((r.status, r.json["valid"], r.json["rewritten"]), (3, False, False), r)
        self.assertEqual(len(r.json["errors"]), 2, r.json["errors"])
        self.assertTrue(all(e.startswith("ai_tool.stages.") for e in r.json["errors"]), r.json["errors"])
        self.assertRegex(r.json["errors"][0], r"^ai_tool\.stages\.plan: codex does not list the model no-such-model")
        self.assertRegex(r.json["errors"][1], r"^ai_tool\.stages\.build\.hard: gemini-4-carbon on antigravity takes")
        with open(path) as fh:
            self.assertEqual(fh.read(), before)

        # Valid stages pass even though codex and antigravity are not installed on this sealed machine.
        good = k.change(k.profile(), {"ai_tool.stages": {
            "on": True,
            "plan": {"driver": "codex", "model": "gpt-6.2-astra", "effort": "high"},
            "build": {
                "driver": "antigravity",
                "model": "gemini-4-neon",
                "effort": "medium",
                "hard": {"driver": "antigravity", "model": "gemini-4-neon", "effort": "high"},
            },
            "review": {"driver": "claude-code", "model": "opus", "effort": "xhigh"},
        }})
        a2, _ = self.tree(good)
        ok = a2.run("setup", "check")
        self.assertEqual((ok.status, ok.json["valid"], ok.json["errors"]), (0, True, []), ok)

    def test_what_the_profile_points_at_that_the_tree_does_not_hold_is_listed(self):
        with open(os.path.join(k.ROOT, "profile", "example.json")) as fh:
            example = json.load(fh)
        a, path = self.tree(example)
        r = a.run("setup", "check")
        self.assertEqual((r.status, r.json["valid"]), (0, True), r)
        missing = {m["setting"]: m["names"] for m in r.json["not_in_tree"]}
        for setting, names in (("rulebooks.project_instructions", "AGENTS.md"), ("rulebooks.testing", "docs/testing.md"),
                               ("rulebooks.additions.testing", "docs/test-map.md"),
                               ("rulebooks.test_environment", "docs/test-environment.md"),
                               ("routing.procedures.mobile_release", "playbooks/mobile-release.md"),
                               ("monitoring.errors_from[0].reader", "read-sentry"),
                               ("cloud.backups.restore_record", "docs/restore-tests.md"),
                               ("cloud.database.decision", "docs/decisions/0002-database.md"),
                               ("domain.rules[0].source", "docs/privacy.md")):
            self.assertEqual(missing.get(setting), names, setting)
        # Never listed: the default rulebook, a playbook Zuuba ships, and the places things are written to later.
        for setting in ("rulebooks.workflow", "routing.orders.prod_bug", "routing.procedures.deploy",
                        "code_home.merge.batch_worktree", "code_home.documents.specs", "rulebooks.decisions"):
            self.assertNotIn(setting, missing)
        os.makedirs(os.path.join(a.repo, "docs"))
        for name in ("AGENTS.md", "docs/testing.md"):
            with open(os.path.join(a.repo, name), "w") as fh:
                fh.write("x\n")
        os.makedirs(os.path.join(a.repo, "playbooks", "mobile-release.md"))
        after = {m["setting"] for m in a.run("setup", "check").json["not_in_tree"]}
        self.assertEqual(set(missing) - after, {"rulebooks.project_instructions", "rulebooks.testing",
                                                 "routing.procedures.mobile_release"})

    def test_it_checks_the_proposal_in_the_tree_it_is_run_in_and_leaves_the_main_checkout_alone(self):
        a, path = self.tree()
        git(a.repo, "add", ".")
        git(a.repo, "commit", "-q", "-m", "a profile on the main checkout's branch")
        with open(path) as fh:
            main_copy = fh.read()
        tree = os.path.join(a.dir, "proposal")
        git(a.repo, "worktree", "add", "-q", "-b", "zuuba-setup", tree, "HEAD")
        p = subprocess.run([sys.executable, k.ZUUBA, "setup", "check"], cwd=tree, env=a.env, capture_output=True, text=True)
        answer = json.loads(p.stdout)
        self.assertEqual((p.returncode, answer["file"], answer["rewritten"]),
                         (0, os.path.join(tree, ".zuuba", "profile.json"), True), p.stdout)
        with open(path) as fh:
            self.assertEqual(fh.read(), main_copy)


if __name__ == "__main__":
    unittest.main()
