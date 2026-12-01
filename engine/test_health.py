"""The health ladder: where a project stands, rung by rung.

Each rung is met, not met, or cannot be told, and says what it went by. The
answer comes from the profile in force, the files on the project's main branch
and the rules the code host enforces on that branch; reading it changes
nothing. A rung is never called met because a setting names a file that is not
there, and never called missing because the code host could not be asked.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import health  # noqa: E402
import testkit as k  # noqa: E402
from context import Context  # noqa: E402
from testkit import World, sandbox  # noqa: E402

# The code host's tool, answering `api <path>` from a file and refusing
# everything else, as a host that is out of reach or unwilling would.
STUB_HOST = r'''#!/bin/bash
echo "$*" >> "$STUB_DIR/host.log"
if [ "$1" = api ] && [ $# -eq 2 ]; then
  f="$STUB_DIR/api/$(echo "$2" | sed 's#/#__#g').json"
  [ -f "$f" ] || { echo "gh: Not Found (HTTP 404)" >&2; exit 1; }
  cat "$f"; exit 0
fi
exit 3
'''
REPO = "repos/example-founder/paperboat"   # the repository in the profile the tests use
NOW = "2026-11-26T10:00:00+00:00"

PULL_REQUEST = {"type": "pull_request", "parameters": {"required_approving_review_count": 0}}
STATUS_CHECKS = {"type": "required_status_checks",
                 "parameters": {"required_status_checks": [{"context": "checks"}, {"context": "guards"}]}}
NOTHING_RECORDED = {"cloud.database": None, "cloud.backups": None, "cloud.cache": None, "cloud.security_review": None}
# Rungs four to eight, each given what it needs.
OWN_PLAYBOOKS = {"routing.procedures.deploy": "ops/release.md", "routing.procedures.log_triage": "ops/triage.md"}
RECORDS = {"cloud.database": {"choice": "a managed relational database"},
           "cloud.backups": {"keeps_days": 14, "restore_record": "docs/restore-test.md"},
           "cloud.cache": {"choice": "none", "decision": "docs/decisions/no-cache.md"},
           "cloud.security_review": "docs/security-review.md"}
FILES = {"ops/release.md": "how\n", "ops/triage.md": "how\n", "docs/restore-test.md": "restored\n",
         "docs/decisions/no-cache.md": "measured\n", "docs/security-review.md": "reviewed\n",
         "src/cart.py": "x = 1\n", "tests/test_cart.py": "assert True\n"}


def host(box, rules=None, branch=None, protection=None, about=None):
    """What the code host answers. Anything left out, it does not have."""
    folder = os.path.join(box.dir, "api")
    os.makedirs(folder, exist_ok=True)
    for name in os.listdir(folder):
        os.unlink(os.path.join(folder, name))
    k.write_stub(os.path.join(box.bin, "gh"), STUB_HOST)
    answers = {REPO + "/rules/branches/main": rules, REPO + "/branches/main": branch,
               REPO + "/branches/main/protection": protection, REPO: about}
    for path, answer in answers.items():
        if answer is not None:
            with open(os.path.join(folder, path.replace("/", "__") + ".json"), "w") as fh:
                json.dump(answer, fh)
    return box


def open_host(box, rules=(), **more):
    """A host that answers, with these rule sets and a branch nothing else protects."""
    return host(box, rules=list(rules), branch={"name": "main", "protected": False}, **more)


def land(repo, files, when="2026-11-01T09:00:00+00:00", push=False):
    """Commit files on the branch that is checked out, dated `when`."""
    for path, text in files.items():
        full = os.path.join(repo, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as fh:
            fh.write(text)
    env = dict(k.base_env(), GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    for args in (["add", "-A"], ["commit", "-q", "-m", "files"]) + ((["push", "-q", "origin", "HEAD"],) if push else ()):
        p = subprocess.run(["git"] + args, cwd=repo, env=env, capture_output=True, text=True)
        assert p.returncode == 0, p.stderr


def look(box, now=NOW, **settings):
    """The health check's answer for a box, with `settings` laid over the
    profile in force by dotted name. Every test starts from a project that has
    recorded nothing for the last three rungs, whatever the example profile
    shows, and with no playbook shipped. The settings are laid over in memory,
    so the tests hold whether or not the profile format has them yet."""
    env = dict(box.env, ZUUBA_TEST_NOW=now)
    with mock.patch.dict(os.environ, env, clear=True), \
            mock.patch.object(health, "SHIPPED", os.path.join(box.dir, "shipped")):
        ctx = Context(checkout=box.repo, need_machine=False)
        ctx.profile = k.change(k.change(ctx.profile, NOTHING_RECORDED), settings)
        answer = health.report(ctx)
    return answer, {row["rung"]: row for row in answer["rungs"]}


def status(box, rung, **settings):
    return look(box, **settings)[1][rung]["status"]


class Ladder(unittest.TestCase):
    def test_every_rung_is_answered_in_the_ladders_order_with_what_it_went_by(self):
        sb = open_host(sandbox(self))
        answer, _rungs = look(sb)
        self.assertEqual([r["rung"] for r in answer["rungs"]],
                         ["code_review", "tests", "automated_checks", "deploy", "monitoring", "backups", "caching",
                          "security"])
        for row in answer["rungs"]:
            self.assertIn(row["status"], ("met", "not_met", "cannot_tell"), row)
            self.assertTrue(row["evidence"] and all(isinstance(line, str) and line for line in row["evidence"]), row)
            # What is missing is said for a rung that is not met, and only for one.
            self.assertEqual(bool(row["missing"]), row["status"] == "not_met", row)
        self.assertEqual(answer["files_from"], "refs/heads/main")

    def test_next_is_the_lowest_rung_that_is_not_met_and_nothing_when_all_are(self):
        sb = sandbox(self)
        land(sb.repo, FILES)
        whole = dict(OWN_PLAYBOOKS, **RECORDS)
        host(sb, rules=[PULL_REQUEST, STATUS_CHECKS], branch={"protected": False})
        answer, rungs = look(sb, **whole)
        self.assertEqual({name: row["status"] for name, row in rungs.items() if row["status"] != "met"}, {})
        self.assertIsNone(answer["next"])

        open_host(sb, rules=[PULL_REQUEST])          # the host stops requiring checks
        self.assertEqual(look(sb, **whole)[0]["next"], "automated_checks")
        self.assertEqual(look(sb, **dict(whole, **{"cloud.cache": None}))[0]["next"], "automated_checks")
        open_host(sb, rules=[PULL_REQUEST, STATUS_CHECKS])
        self.assertEqual(look(sb, **dict(whole, **{"cloud.cache": None}))[0]["next"], "caching")
        # A rung that cannot be told is not passed over.
        host(sb)
        self.assertEqual(look(sb, **whole)[0]["next"], "code_review")

    def test_the_command_prints_the_same_answer(self):
        sb = open_host(sandbox(self))
        printed = io.StringIO()
        with mock.patch.dict(os.environ, sb.env, clear=True), contextlib.redirect_stdout(printed):
            health.cmd_health(Context(checkout=sb.repo, need_machine=False), None)
        answer = json.loads(printed.getvalue())
        self.assertEqual((answer["ok"], answer["next"], len(answer["rungs"])), (True, "code_review", 8))

    def test_reading_changes_nothing_on_the_code_host_or_in_the_checkout(self):
        sb = open_host(sandbox(self), rules=[PULL_REQUEST])
        before = k.git(sb.repo, "status", "--porcelain"), k.git(sb.repo, "rev-parse", "HEAD")
        look(sb)
        with open(os.path.join(sb.dir, "host.log")) as fh:
            asked = fh.read().splitlines()
        self.assertTrue(asked)
        for line in asked:
            self.assertRegex(line, r"^api repos/[\w./-]+$")     # a plain read: no method, no fields
        self.assertEqual((k.git(sb.repo, "status", "--porcelain"), k.git(sb.repo, "rev-parse", "HEAD")), before)


class CodeHost(unittest.TestCase):
    def test_code_review_is_met_only_when_the_main_branch_takes_changes_through_a_pull_request(self):
        sb = sandbox(self)
        _answer, rungs = look(open_host(sb, rules=[PULL_REQUEST]))
        self.assertEqual(rungs["code_review"]["status"], "met")
        self.assertRegex(" ".join(rungs["code_review"]["evidence"]), "only through a pull request")
        self.assertRegex(rungs["code_review"]["evidence"][0], "over 300 lines of code, from 4 code files, and on its risk paths .3.")

        # A rule set with other rules in it, and a branch nothing else protects.
        _answer, rungs = look(open_host(sb, rules=[{"type": "deletion"}, {"type": "non_fast_forward"}]))
        self.assertEqual(rungs["code_review"]["status"], "not_met")
        self.assertRegex(rungs["code_review"]["missing"][0], "main branch takes changes only through a pull request")
        self.assertEqual(status(open_host(sb), "code_review"), "not_met")

    def test_zuubas_own_guards_count_where_the_code_host_enforces_nothing_and_the_answer_says_so(self):
        sb = sandbox(self)
        self.assertEqual(status(open_host(sb), "code_review"), "not_met")
        self.assertEqual(status(open_host(sb), "automated_checks"), "not_met")
        # The project points git at Zuuba's hooks, as guards/README.md says.
        k.git(sb.repo, "config", "core.hooksPath", os.path.join(k.ROOT, "guards", "git-hooks"))
        _answer, rungs = look(open_host(sb))
        for rung in ("code_review", "automated_checks"):
            self.assertEqual(rungs[rung]["status"], "met", rung)
            self.assertRegex(rungs[rung]["evidence"][-1], "guards hold this on this machine; the code host does not enforce it")
        # A hook of the project's own that does not call the guard is not one of Zuuba's.
        own = os.path.join(sb.dir, "own-hooks")
        os.makedirs(own)
        k.write_stub(os.path.join(own, "pre-push"), "#!/bin/sh\nexit 0\n")
        k.git(sb.repo, "config", "core.hooksPath", own)
        self.assertEqual(status(open_host(sb), "code_review"), "not_met")
        # Where the code host does enforce it, that is what the answer goes by.
        k.git(sb.repo, "config", "core.hooksPath", os.path.join(k.ROOT, "guards", "git-hooks"))
        _answer, rungs = look(open_host(sb, rules=[PULL_REQUEST]))
        self.assertRegex(rungs["code_review"]["evidence"][-1], "only through a pull request")

    def test_the_branchs_own_protection_counts_as_much_as_a_rule_set(self):
        sb = sandbox(self)
        guarded = {"protected": True, "protection": {"enabled": True, "required_status_checks": {
            "enforcement_level": "non_admins", "contexts": ["checks"], "checks": [{"context": "checks", "app_id": 1}]}}}
        host(sb, rules=[], branch=guarded,
             protection={"required_pull_request_reviews": {"required_approving_review_count": 0}})
        _answer, rungs = look(sb)
        self.assertEqual((rungs["code_review"]["status"], rungs["automated_checks"]["status"]), ("met", "met"))
        self.assertRegex(rungs["automated_checks"]["evidence"][-1], "requires these to pass .*: checks$")
        # The host lists a required check in two ways, an older and a newer: either is read.
        for listed in ({"contexts": ["lint"], "checks": []}, {"contexts": [], "checks": [{"context": "unit", "app_id": 1}]}):
            host(sb, rules=[], branch={"protected": True, "protection": {"required_status_checks": listed}})
            _answer, rungs = look(sb)
            self.assertEqual(rungs["automated_checks"]["status"], "met", listed)
            self.assertRegex(rungs["automated_checks"]["evidence"][-1], ": (lint|unit)$")

        # Protected against force and deletion only: a change still lands without a pull request.
        host(sb, rules=[], branch={"protected": True, "protection": {"enabled": True}},
             protection={"allow_force_pushes": {"enabled": False}})
        _answer, rungs = look(sb)
        self.assertEqual((rungs["code_review"]["status"], rungs["automated_checks"]["status"]), ("not_met", "not_met"))

    def test_a_protected_branch_whose_rules_are_not_shown_cannot_be_told(self):
        sb = host(sandbox(self), rules=[], branch={"protected": True, "protection": {"enabled": True}})
        _answer, rungs = look(sb)
        self.assertEqual(rungs["code_review"]["status"], "cannot_tell")
        self.assertRegex(rungs["code_review"]["evidence"][-1], "could not be read from the code host: gh: Not Found .HTTP 404.$")
        # What it requires to pass is shown to anyone, so that rung is told.
        self.assertEqual(rungs["automated_checks"]["status"], "not_met")

    def test_a_code_host_that_does_not_answer_leaves_its_two_rungs_untold_and_no_other(self):
        sb = sandbox(self)
        land(sb.repo, FILES)
        told = {name: row["status"] for name, row in look(open_host(sb), **OWN_PLAYBOOKS)[1].items()}
        host(sb)                                          # every question is refused
        _answer, rungs = look(sb, **OWN_PLAYBOOKS)
        self.assertEqual((rungs["code_review"]["status"], rungs["automated_checks"]["status"]),
                         ("cannot_tell", "cannot_tell"))
        self.assertEqual(rungs["code_review"]["missing"], [])
        # Why: what the host said, once, and not the questions that were put to it.
        self.assertRegex(rungs["code_review"]["evidence"][-1], "from the code host: gh: Not Found .HTTP 404.$")
        for name in ("tests", "deploy", "monitoring", "backups", "caching", "security"):
            self.assertEqual(rungs[name]["status"], told[name], name)

        # A host that refuses without a word (the test kit's own stand-in does) is said to have given no reason.
        _answer, rungs = look(sandbox(self))
        self.assertRegex(rungs["automated_checks"]["evidence"][-1], "from the code host: it gave no reason$")

        # With no tool for the code host on this machine at all, the same: a PATH that holds git and nothing else.
        only_git = k.tmp(self, "zuuba-path-")
        os.symlink(shutil.which("git"), os.path.join(only_git, "git"))
        with mock.patch.dict(sb.env, {"PATH": only_git}):
            _answer, rungs = look(sb, **OWN_PLAYBOOKS)
        self.assertEqual((rungs["code_review"]["status"], rungs["tests"]["status"]), ("cannot_tell", "met"))

    def test_half_an_answer_is_enough_to_say_yes_and_never_enough_to_say_no(self):
        sb = sandbox(self)
        host(sb, rules=[PULL_REQUEST, STATUS_CHECKS])     # the branch itself is not described
        _answer, rungs = look(sb)
        self.assertEqual((rungs["code_review"]["status"], rungs["automated_checks"]["status"]), ("met", "met"))
        host(sb, rules=[])
        _answer, rungs = look(sb)
        self.assertEqual((rungs["code_review"]["status"], rungs["automated_checks"]["status"]),
                         ("cannot_tell", "cannot_tell"))
        host(sb, branch={"protected": False})             # the rule sets are not listed
        _answer, rungs = look(sb)
        self.assertEqual((rungs["code_review"]["status"], rungs["automated_checks"]["status"]),
                         ("cannot_tell", "cannot_tell"))
        # Two questions refused for the same reason: the reason is given once.
        host(sb, branch={"protected": True})
        _answer, rungs = look(sb)
        self.assertEqual(rungs["code_review"]["status"], "cannot_tell")
        self.assertRegex(rungs["code_review"]["evidence"][-1], "from the code host: gh: Not Found .HTTP 404.$")

    def test_automated_checks_are_met_when_the_code_host_requires_a_check_to_pass(self):
        sb = sandbox(self)
        _answer, rungs = look(open_host(sb, rules=[STATUS_CHECKS]))
        self.assertEqual(rungs["automated_checks"]["status"], "met")
        self.assertRegex(rungs["automated_checks"]["evidence"][-1], ": checks, guards$")
        self.assertEqual(status(open_host(sb, rules=[{"type": "workflows"}]), "automated_checks"), "met")
        # A rule that requires checks and names none requires nothing.
        empty = {"type": "required_status_checks", "parameters": {"required_status_checks": []}}
        _answer, rungs = look(open_host(sb, rules=[PULL_REQUEST, empty]))
        self.assertEqual(rungs["automated_checks"]["status"], "not_met")
        self.assertRegex(rungs["automated_checks"]["missing"][0], "required on the main branch")

    def test_the_hosts_own_safety_features_are_evidence_for_security_when_an_owner_can_see_them(self):
        sb = sandbox(self)
        _answer, rungs = look(open_host(sb, about={"private": True, "security_and_analysis": {
            "secret_scanning": {"status": "enabled"}, "secret_scanning_push_protection": {"status": "disabled"}}}))
        said = " | ".join(rungs["security"]["evidence"])
        self.assertRegex(said, "scanning the repository for secrets is on")
        self.assertRegex(said, "refusing a push that holds a secret is off")
        self.assertNotRegex(said, "known hole")            # the host said nothing about it
        _answer, rungs = look(open_host(sb, about={"private": True}))
        self.assertRegex(" | ".join(rungs["security"]["evidence"]), "could not be read: .*only to an owner")


class Files(unittest.TestCase):
    def test_tests_are_met_by_files_that_look_like_tests_on_the_main_branch(self):
        sb = open_host(sandbox(self))
        land(sb.repo, {"src/cart.py": "x = 1\n", "src/latest.py": "y = 2\n", "docs/specs/login.md": "the product spec\n",
                       "tests/README.md": "how to run\n", "tests/fixtures/order.json": "{}\n"})
        _answer, rungs = look(sb)
        self.assertEqual(rungs["tests"]["status"], "not_met")
        self.assertRegex(rungs["tests"]["evidence"][-1], "no file on the main branch looks like a test")
        self.assertRegex(rungs["tests"]["evidence"][0], "a run of its own for: before_review, release")

        for path in ("tests/cart.py", "src/test_cart.py", "pkg/cart_test.go", "web/cart.test.ts", "web/cart.spec.js",
                     "app/src/CartTest.java", "ios/CartTests.swift", "web/__tests__/cart.js", "spec/cart_spec.rb"):
            box = open_host(sandbox(self))
            land(box.repo, {path: "a test\n"})
            _answer, rungs = look(box)
            self.assertEqual(rungs["tests"]["status"], "met", path)
            self.assertRegex(rungs["tests"]["evidence"][-1], "files on the main branch that look like tests: 1, for example " + path)

    def test_only_what_is_on_the_main_branch_counts(self):
        sb = open_host(sandbox(self))
        with open(os.path.join(sb.repo, "test_new.py"), "w") as fh:     # written, never committed
            fh.write("assert True\n")
        self.assertEqual(status(sb, "tests"), "not_met")

        # With an origin, it is origin's main branch as last fetched: not a branch that is open here.
        w = World(self)
        a = open_host(w.machine("maca"))
        k.git(a.repo, "checkout", "-q", "-b", "work")
        land(a.repo, {"tests/test_cart.py": "assert True\n"})
        answer, rungs = look(a)
        self.assertEqual((answer["files_from"], rungs["tests"]["status"]), ("refs/remotes/origin/main", "not_met"))
        k.git(a.repo, "push", "-q", "origin", "work:main")
        k.git(a.repo, "fetch", "-q", "origin")
        self.assertEqual(status(a, "tests"), "met")

    def test_deploy_is_met_by_a_release_playbook_that_exists(self):
        sb = open_host(sandbox(self))
        _answer, rungs = look(sb, **{"routing.procedures.deploy": None, "cloud.provider": "a-cloud", "cloud.region": "north"})
        self.assertEqual(rungs["deploy"]["status"], "not_met")
        self.assertRegex(rungs["deploy"]["missing"][0], "a written release procedure")
        self.assertRegex(rungs["deploy"]["evidence"][0], "where the product runs: a-cloud north$")

        # Named, and not there: neither among the project's files nor among the playbooks Zuuba ships.
        for name in ("ops/release.md", "deploy"):
            _answer, rungs = look(sb, **{"routing.procedures.deploy": name})
            self.assertEqual(rungs["deploy"]["status"], "not_met", name)
            self.assertRegex(rungs["deploy"]["evidence"][-1], "names %s as the release playbook, and there is no such" % name)

        land(sb.repo, {"ops/release.md": "how\n", "ops/skills/release/SKILL.md": "how\n", "deploy/run.sh": "#!/bin/sh\n"})
        self.assertEqual(status(sb, "deploy", **{"routing.procedures.deploy": "ops/release.md"}), "met")
        self.assertEqual(status(sb, "deploy", **{"routing.procedures.deploy": "ops/skills/release"}), "met")
        # A folder of the project's that happens to share a shipped playbook's name is not that playbook.
        self.assertEqual(status(sb, "deploy", **{"routing.procedures.deploy": "deploy"}), "not_met")
        os.makedirs(os.path.join(sb.dir, "shipped", "deploy"))
        with open(os.path.join(sb.dir, "shipped", "deploy", "SKILL.md"), "w") as fh:
            fh.write("shipped\n")
        _answer, rungs = look(sb, **{"routing.procedures.deploy": "deploy", "cloud": None})
        self.assertEqual(rungs["deploy"]["status"], "met")
        self.assertRegex(rungs["deploy"]["evidence"][0], "does not say where the product runs")

    def test_deploy_says_what_zuuba_has_earned_at_releasing_when_the_code_host_can_be_reached(self):
        w = World(self)
        a = open_host(w.machine("maca"))
        land(a.repo, {"ops/release.md": "how\n"}, push=True)
        k.git(a.repo, "fetch", "-q", "origin")
        for _ in range(4):
            a.run("power", "clean", "deploy")           # three clean runs climb one level; one more is counted
        _answer, rungs = look(a, **{"routing.procedures.deploy": "ops/release.md"})
        self.assertEqual(rungs["deploy"]["status"], "met")
        self.assertRegex(rungs["deploy"]["evidence"][-1], "level for releasing is heads_up .clean releases counted at that level: 1.")

    def test_monitoring_needs_a_source_a_playbook_that_exists_and_times_to_read_at(self):
        sb = open_host(sandbox(self))
        land(sb.repo, {"ops/triage.md": "how\n"})
        whole = {"routing.procedures.log_triage": "ops/triage.md", "monitoring.triage_times": ["07:00", "19:00"],
                 "monitoring.errors_from": [{"tool": "error-tracker"}, {"tool": "server-logs", "where": "production"}],
                 "monitoring.usage_from": [{"tool": "usage-tool"}]}
        _answer, rungs = look(sb, **whole)
        self.assertEqual((rungs["monitoring"]["status"], rungs["monitoring"]["missing"]), ("met", []))
        self.assertEqual(rungs["monitoring"]["evidence"],
                         ["production errors are read from: error-tracker, server-logs",
                          "they are read with the playbook ops/triage.md", "times a day they are read: 2",
                          "usage is read from: usage-tool"])
        for change, lacks in (({"monitoring.errors_from": []}, "somewhere production errors are read from"),
                              ({"monitoring.triage_times": []}, "times of day"),
                              ({"routing.procedures.log_triage": None}, "a playbook that reads production errors"),
                              ({"routing.procedures.log_triage": "ops/gone.md"}, "the playbook the profile names")):
            _answer, rungs = look(sb, **dict(whole, **change))
            self.assertEqual(rungs["monitoring"]["status"], "not_met", change)
            self.assertEqual(len(rungs["monitoring"]["missing"]), 1, change)
            self.assertRegex(rungs["monitoring"]["missing"][0], lacks)
        # Usage is evidence, not part of the rung.
        self.assertEqual(status(sb, "monitoring", **dict(whole, **{"monitoring.usage_from": []})), "met")


class Records(unittest.TestCase):
    def test_backups_are_met_only_by_a_restore_that_was_done_and_written_down(self):
        sb = open_host(sandbox(self))
        land(sb.repo, {"docs/restore-test.md": "restored\n"}, when="2026-11-01T09:00:00+00:00")
        database = {"cloud.database": {"choice": "a managed relational database"}}

        # The profile does not say what keeps the data: that is a missing fact, not a missing backup.
        _answer, rungs = look(sb)
        self.assertEqual((rungs["backups"]["status"], rungs["backups"]["missing"]), ("cannot_tell", []))

        _answer, rungs = look(sb, **database)
        self.assertEqual(rungs["backups"]["status"], "not_met")
        self.assertEqual(len(rungs["backups"]["missing"]), 2)

        # Backups that nobody has restored from are not the rung.
        _answer, rungs = look(sb, **dict(database, **{"cloud.backups": {"keeps_days": 14}}))
        self.assertEqual(rungs["backups"]["status"], "not_met")
        self.assertRegex(rungs["backups"]["missing"][0], "a restore from a backup, done once as a test")
        self.assertRegex(" | ".join(rungs["backups"]["evidence"]), "kept in: a managed relational database .*14 days ago")

        _answer, rungs = look(sb, **dict(database, **{"cloud.backups": {"restore_record": "docs/never-written.md"}}))
        self.assertEqual(rungs["backups"]["status"], "not_met")
        self.assertRegex(rungs["backups"]["evidence"][-1], "docs/never-written.md .* is not on the main branch")

        _answer, rungs = look(sb, **dict(database, **{"cloud.backups": {"restore_record": "docs/restore-test.md"}}))
        self.assertEqual(rungs["backups"]["status"], "met")
        self.assertRegex(rungs["backups"]["evidence"][-1], r"docs/restore-test.md, last changed on 2026-11-01 \(25 days ago\)")
        # How old the record is, is evidence; whether that is too old is the manager's call.
        _answer, rungs = look(sb, now="2028-11-01T09:00:00+00:00",
                              **dict(database, **{"cloud.backups": {"restore_record": "docs/restore-test.md"}}))
        self.assertEqual(rungs["backups"]["status"], "met")
        self.assertRegex(rungs["backups"]["evidence"][-1], r"\(731 days ago\)")

    def test_a_product_that_keeps_no_data_has_nothing_to_back_up(self):
        sb = open_host(sandbox(self))
        _answer, rungs = look(sb, **{"cloud.database": {"choice": "none"}})
        self.assertEqual(rungs["backups"]["status"], "met")
        self.assertRegex(rungs["backups"]["evidence"][0], "keeps no data of its own")

    def test_caching_is_met_by_a_decision_either_way_and_none_needs_its_reason_written(self):
        sb = open_host(sandbox(self))
        land(sb.repo, {"docs/decisions/no-cache.md": "measured\n"})
        _answer, rungs = look(sb)
        self.assertEqual(rungs["caching"]["status"], "not_met")
        self.assertRegex(rungs["caching"]["missing"][0], "a decision, from measurements")

        _answer, rungs = look(sb, **{"cloud.cache": {"choice": "a managed key-value store"}})
        self.assertEqual(rungs["caching"]["status"], "met")
        self.assertEqual(rungs["caching"]["evidence"], ["the product has a cache: a managed key-value store",
                                                        "no decision record says why"])

        self.assertEqual(status(sb, "caching", **{"cloud.cache": {"choice": "none"}}), "not_met")
        self.assertEqual(status(sb, "caching", **{"cloud.cache": {"choice": "none", "decision": "docs/gone.md"}}), "not_met")
        _answer, rungs = look(sb, **{"cloud.cache": {"choice": "none", "decision": "docs/decisions/no-cache.md"}})
        self.assertEqual(rungs["caching"]["status"], "met")
        self.assertRegex(rungs["caching"]["evidence"][0], "needs no cache; the reason is in docs/decisions/no-cache.md")

    def test_security_needs_a_review_on_record_and_risk_paths(self):
        sb = open_host(sandbox(self))
        land(sb.repo, {"docs/security-review.md": "reviewed\n"}, when="2026-10-27T10:00:00+00:00")
        _answer, rungs = look(sb)
        self.assertEqual(rungs["security"]["status"], "not_met")
        self.assertRegex(rungs["security"]["missing"][0], "a security review of the system as it stands")

        reviewed = {"cloud.security_review": "docs/security-review.md"}
        _answer, rungs = look(sb, **reviewed)
        self.assertEqual(rungs["security"]["status"], "met")
        self.assertRegex(rungs["security"]["evidence"][0], r"docs/security-review.md, last changed on 2026-10-27 \(30 days ago\)")
        self.assertRegex(rungs["security"]["evidence"][1], "reviewer of their own: 3$")

        _answer, rungs = look(sb, **dict(reviewed, **{"code_home.review.risk_paths": []}))
        self.assertEqual(rungs["security"]["status"], "not_met")
        self.assertRegex(rungs["security"]["missing"][0], "risk paths in the profile")
        _answer, rungs = look(sb, **{"cloud.security_review": "docs/gone.md"})
        self.assertEqual(rungs["security"]["status"], "not_met")
        self.assertRegex(rungs["security"]["missing"][0], "the security review the profile names")

    def test_a_profile_with_no_cloud_section_is_answered_too(self):
        sb = open_host(sandbox(self))
        _answer, rungs = look(sb, **{"cloud": None})
        self.assertEqual((rungs["backups"]["status"], rungs["caching"]["status"], rungs["security"]["status"]),
                         ("cannot_tell", "not_met", "not_met"))


class CommandLine(unittest.TestCase):
    def test_the_health_check_runs_from_the_command_line_before_a_machine_is_installed(self):
        sb = k.sandbox(self)
        os.unlink(os.path.join(sb.home, "machine.json"))
        r = sb.run("health")
        self.assertEqual(r.status, 0, r)
        self.assertTrue(r.json["ok"])
        self.assertTrue(r.json["rungs"])
        self.assertTrue(all(rung["status"] in ("met", "not_met", "cannot_tell") for rung in r.json["rungs"]))


if __name__ == "__main__":
    unittest.main()
