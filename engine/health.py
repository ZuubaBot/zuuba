"""health: where a project stands on the health ladder.

The ladder is the order a project gets safer in: code review, tests, automated
checks, deploy, monitoring, backups, caching, security. What each rung means,
why it comes before the next and what to propose when one is missing is the
manager's judgement (hats/zuuba/health-ladder.md). This module answers only
what a program can see, the same way every time. For each rung:

  met          what the rung needs was found
  not_met      it was looked for and is not there
  cannot_tell  what would show it could not be read: the code host did not
               answer, or the profile does not say

with the evidence it went by. Evidence comes from three places and nowhere
else: the profile in force, the files on the project's main branch as this
machine last fetched it, and the rules the code host enforces on that branch.
Nothing is changed, here or on the host.

"Met" means the thing exists. Whether it is any good (a review that reads,
tests that would fail, a backup that restores everything) is never claimed
here.
"""

import datetime as dt
import os
import re
from urllib.parse import quote

import merge
import shared
from base import now_utc, out, sh
from profilestore import ROOT

MET, NOT_MET, CANNOT_TELL = "met", "not_met", "cannot_tell"
RUNGS = ("code_review", "tests", "automated_checks", "deploy", "monitoring", "backups", "caching", "security")

# The playbooks Zuuba ships: a profile routes to one of these by name, or to
# one of the project's own by path.
SHIPPED = os.path.join(ROOT, "playbooks")
# What a profile says when the project decided to have none of something.
NONE = "none"

# A file that looks like a test, by where it is or what it is called: a folder
# named test, tests or __tests__, or a file named test_thing.py, thing_test.go,
# thing.test.ts, thing.spec.js, ThingTest.java, ThingTests.swift.
TEST_FILE = re.compile(r"(^|/)(tests?|__tests__)/"
                       r"|(^|/)test_[^/]*\.[^/.]+$"
                       r"|(^|/)[^/]+[._-](test|spec)\.[^/.]+$"
                       r"|(^|/)[^/]*[a-z0-9]Tests?\.[^/.]+$")
# Documents and data kept beside tests are not tests.
NOT_A_TEST = re.compile(r"\.(md|txt|json|ya?ml|csv|snap|lock|png|jpe?g|gif|svg|pdf)$", re.I)
LOOKED_FOR = ("a folder named test, tests or __tests__, or a file named like test_thing, thing_test, "
              "thing.test, thing.spec, ThingTest or ThingTests")


# --- the files on the main branch ----------------------------------------------

def main_tree(ctx):
    """(ref, paths): every file on the project's main branch, as this machine
    last fetched it. Before the project has an origin its own main branch is
    read, then whatever is checked out. A repository with no commit has no
    files."""
    for ref in ("refs/remotes/origin/" + ctx.main, "refs/heads/" + ctx.main, "HEAD"):
        p = sh(["git", "-C", ctx.checkout, "ls-tree", "-r", "--name-only", ref], check=False)
        if p.returncode == 0:
            return ref, p.stdout.splitlines()
    return None, []


def in_tree(path, files):
    """Is `path` a file on the main branch, or a folder with something in it?"""
    path = path.rstrip("/")
    return path in files or any(f.startswith(path + "/") for f in files)


def playbook_found(name, files):
    """A playbook the profile routes to: one Zuuba ships, or one of the
    project's own (a file, or a folder in the skill format)."""
    name = name.rstrip("/")
    return (os.path.isfile(os.path.join(SHIPPED, name, "SKILL.md")) or name in files
            or name + "/SKILL.md" in files)


def last_changed(ctx, ref, path):
    """(date, days ago) of the last change to `path` on the main branch;
    (None, None) when git cannot say."""
    # Seconds since 1970, not a written date: git writes those differently from version to version.
    p = sh(["git", "-C", ctx.checkout, "log", "-1", "--format=%ct", ref, "--", path], check=False)
    try:
        when = dt.datetime.fromtimestamp(int(p.stdout.strip()), dt.timezone.utc)
    except ValueError:
        return None, None
    return when.date().isoformat(), max((now_utc() - when).days, 0)


def on_record(ctx, ref, path, what):
    """One line of evidence for a document the profile names."""
    date, days = last_changed(ctx, ref, path)
    if date is None:
        return "%s is on record in %s" % (what, path)
    return "%s is on record in %s, last changed on %s (%d days ago)" % (what, path, date, days)


# --- the code host ---------------------------------------------------------------

def ask_host(ctx, path):
    """One read-only question to the code host: (answer, None), or (None, why)."""
    try:
        return merge.gh_json(ctx, ["api", path]), None
    except (RuntimeError, ValueError, OSError) as e:
        # Only what the host itself said, not which question was put to it.
        said = " ".join(str(e).split(" failed:", 1)[-1].split())[:200]
        return None, said or "it gave no reason"


def host_rules(ctx):
    """What the code host enforces on the main branch. The one place in this
    module that knows the host's own names.

      pull_request     True: the branch takes changes only through a pull
                       request. False: it does not. None: could not be read.
      required_checks  the names of the checks that must pass before the branch
                       takes a change; [] for none; None: could not be read.
      scanning         {feature: "enabled" | "disabled"} for the host's own
                       safety features, or None: they show only to an owner.
      errors           why, for whatever could not be read.

    A host has two places a rule can live: rule sets, which anyone who can read
    the repository can list, and the branch's own protection, whose details
    may show only to an owner. Both are read; either is enough to say yes, and
    it takes both to say no."""
    repo = "repos/" + ctx.profile["code_home"]["repository"]
    branch = quote(ctx.main, safe="/")
    errors = []
    rules, why = ask_host(ctx, "%s/rules/branches/%s" % (repo, branch))
    rules_read = isinstance(rules, list)
    if not rules_read:
        errors.append(why or "the rule sets were not a list")
    info, why = ask_host(ctx, "%s/branches/%s" % (repo, branch))
    info_read = isinstance(info, dict)
    if not info_read:
        errors.append(why or "the branch was not described")
    if not rules_read and not info_read:
        # The host is not answering: ask nothing more.
        return {"pull_request": None, "required_checks": None, "scanning": None, "errors": sorted(set(errors))}

    kinds = {r.get("type") for r in rules if isinstance(r, dict)} if rules_read else set()
    protected = bool(info.get("protected")) if info_read else False
    own = None   # the branch's own protection, in full
    if protected:
        own, why = ask_host(ctx, "%s/branches/%s/protection" % (repo, branch))
        if not isinstance(own, dict):
            own = None
            errors.append(why or "the branch's protection was not described")

    if "pull_request" in kinds or (own and own.get("required_pull_request_reviews")):
        pull_request = True
    elif not (rules_read and info_read):
        pull_request = None
    elif not protected or own is not None:
        pull_request = False
    else:
        pull_request = None   # protected, and how is not shown to this account

    names = []
    for rule in rules if rules_read else []:
        if not isinstance(rule, dict):
            continue
        if rule.get("type") == "required_status_checks":
            names += [c.get("context") for c in (rule.get("parameters") or {}).get("required_status_checks") or []
                      if isinstance(c, dict)]
        elif rule.get("type") == "workflows":
            names.append("a required workflow")
    if info_read:
        status = (info.get("protection") or {}).get("required_status_checks") or {}
        names += [c for c in status.get("contexts") or [] if isinstance(c, str)]
        names += [c.get("context") for c in status.get("checks") or [] if isinstance(c, dict)]
    names = sorted({n for n in names if n})
    required_checks = names if names or (rules_read and info_read) else None
    errors = sorted(set(errors))

    scanning = None
    about, _why = ask_host(ctx, repo)
    safety = about.get("security_and_analysis") if isinstance(about, dict) else None
    if isinstance(safety, dict):
        scanning = {key: (safety.get(key) or {}).get("status")
                    for key in ("secret_scanning", "secret_scanning_push_protection", "dependabot_security_updates")
                    if isinstance(safety.get(key), dict)}
    return {"pull_request": pull_request, "required_checks": required_checks, "scanning": scanning, "errors": errors}


SCANNING_WORDS = {"secret_scanning": "scanning the repository for secrets",
                  "secret_scanning_push_protection": "refusing a push that holds a secret",
                  "dependabot_security_updates": "updating a dependency that has a known hole"}


def guards_here(ctx):
    """Are Zuuba's guards in place in this machine's checkout? True when the
    hook git runs before a push hands the push to Zuuba's guard (Zuuba's own
    hook, or a hook of the project's that calls it)."""
    p = sh(["git", "-C", ctx.checkout, "rev-parse", "--git-path", "hooks"], check=False)
    if p.returncode != 0 or not p.stdout.strip():
        return False
    hook = os.path.join(os.path.join(ctx.checkout, p.stdout.strip()), "pre-push")
    try:
        with open(hook, encoding="utf-8", errors="replace") as fh:
            return "guard push" in fh.read()
    except OSError:
        return False


HELD_HERE = ("Zuuba's guards hold this on this machine; the code host does not enforce it, so a change made "
             "where the guards are not installed is not stopped")


# --- the rungs: each answers (status, evidence, missing) -----------------------

def code_review(ctx, _ref, _files, host):
    review = ctx.profile["code_home"]["review"]
    evidence = ["the profile gives a change a reviewer of its own over %d lines of code, from %d code files, and on "
                "its risk paths (%d)" % (review["own_reviewer_over_lines"], review["own_reviewer_from_files"],
                                         len(review["risk_paths"]))]
    rule = "a rule on the code host that the %s branch takes changes only through a pull request" % ctx.main
    if not host["pull_request"] and guards_here(ctx):
        # The owner's decision: a project's own guards count, and the answer says who holds the line.
        return MET, evidence + [HELD_HERE], []
    if host["pull_request"] is None:
        return CANNOT_TELL, evidence + ["the rules on the %s branch could not be read from the code host: %s"
                                        % (ctx.main, "; ".join(host["errors"]) or "it did not say")], []
    if host["pull_request"]:
        return MET, evidence + ["the code host takes changes to the %s branch only through a pull request" % ctx.main], []
    return NOT_MET, evidence + ["the code host lets a change reach the %s branch without a pull request" % ctx.main], [rule]


def tests(ctx, _ref, files, _host):
    checks = ctx.profile["code_home"]["checks"]
    own_runs = [moment for moment in ("before_review", "release") if checks.get(moment)]
    evidence = ["the profile has a run of the checks for every batch" +
                (", and a run of its own for: " + ", ".join(own_runs) if own_runs else "")]
    found = [f for f in files if TEST_FILE.search(f) and not NOT_A_TEST.search(f)]
    if not found:
        return NOT_MET, evidence + ["no file on the %s branch looks like a test (%s)" % (ctx.main, LOOKED_FOR)], \
            ["tests, kept where the project's language expects them"]
    return MET, evidence + ["files on the %s branch that look like tests: %d, for example %s"
                            % (ctx.main, len(found), ", ".join(found[:3]))], []


def automated_checks(ctx, _ref, _files, host):
    guards = ctx.profile["code_home"]["merge"]["guards"]
    evidence = ["Zuuba runs the profile's checks over every batch it lands (guards among them: %d)" % len(guards)]
    required = host["required_checks"]
    if not required and guards_here(ctx):
        return MET, evidence + [HELD_HERE], []
    if required is None:
        return CANNOT_TELL, evidence + ["the checks the %s branch requires could not be read from the code host: %s"
                                        % (ctx.main, "; ".join(host["errors"]) or "it did not say")], []
    if not required:
        return NOT_MET, evidence + ["the code host requires no check to pass before the %s branch takes a change, "
                                    "so a change landed any other way is not checked" % ctx.main], \
            ["checks the code host runs on every change, required on the %s branch" % ctx.main]
    return MET, evidence + ["the code host requires these to pass before the %s branch takes a change: %s"
                            % (ctx.main, ", ".join(required))], []


def deploy(ctx, _ref, files, _host):
    name = ctx.profile["routing"]["procedures"].get("deploy")
    cloud = ctx.profile.get("cloud") or {}
    if cloud.get("provider"):
        evidence = ["the profile says where the product runs: %s" % " ".join(
            x for x in (cloud["provider"], cloud.get("region")) if x)]
    else:
        evidence = ["the profile does not say where the product runs"]
    if not name:
        return NOT_MET, evidence + ["the profile routes releasing to no playbook"], \
            ["a written release procedure, named in the profile's routing"]
    if not playbook_found(name, files):
        return NOT_MET, evidence + ["the profile names %s as the release playbook, and there is no such playbook" % name], \
            ["the release playbook the profile names"]
    evidence.append("releasing follows the playbook %s" % name)
    try:
        power = shared.view(ctx, shared.read(ctx)[1])["powers"]["deploy"]
        evidence.append("Zuuba's own level for releasing is %s (clean releases counted at that level: %d)"
                        % (power["level"], power["clean_runs"]))
    except RuntimeError:
        pass   # the code host is out of reach: what was earned is not evidence today
    return MET, evidence, []


def monitoring(ctx, _ref, files, _host):
    watch = ctx.profile["monitoring"]
    name = ctx.profile["routing"]["procedures"].get("log_triage")
    evidence, missing = [], []
    if watch["errors_from"]:
        evidence.append("production errors are read from: %s" % ", ".join(s["tool"] for s in watch["errors_from"]))
    else:
        evidence.append("the profile names nowhere that production errors are read from")
        missing.append("somewhere production errors are read from")
    if name and playbook_found(name, files):
        evidence.append("they are read with the playbook %s" % name)
    elif name:
        evidence.append("the profile names %s as the playbook that reads errors, and there is no such playbook" % name)
        missing.append("the playbook the profile names for reading errors")
    else:
        evidence.append("the profile routes reading errors to no playbook")
        missing.append("a playbook that reads production errors, named in the profile's routing")
    if watch["triage_times"]:
        evidence.append("times a day they are read: %d" % len(watch["triage_times"]))
    else:
        evidence.append("the profile gives no time of day at which errors are read")
        missing.append("times of day at which errors are read")
    if watch["usage_from"]:
        evidence.append("usage is read from: %s" % ", ".join(s["tool"] for s in watch["usage_from"]))
    return (NOT_MET if missing else MET), evidence, missing


def backups(ctx, ref, files, _host):
    cloud = ctx.profile.get("cloud") or {}
    database, kept = cloud.get("database") or {}, cloud.get("backups") or {}
    if database.get("choice") == NONE:
        return MET, ["the profile says the product keeps no data of its own"], []
    if not database and not kept:
        return CANNOT_TELL, ["the profile says neither what keeps the product's data nor how it is backed up"], []
    evidence = ["the product's data is kept in: %s" % database["choice"]] if database.get("choice") else []
    if kept.get("keeps_days"):
        evidence.append("the profile says the data can be brought back from up to %d days ago" % kept["keeps_days"])
    record = kept.get("restore_record")
    test = "a restore from a backup, done once as a test and written down"
    if not kept:
        return NOT_MET, evidence + ["the profile says nothing about backups"], ["backups of the product's data", test]
    if not record:
        return NOT_MET, evidence + ["the profile names no record of a restore done as a test"], [test]
    if not in_tree(record, files):
        return NOT_MET, evidence + ["the profile names %s as the record of a restore test, and it is not on the %s "
                                    "branch" % (record, ctx.main)], [test]
    return MET, evidence + [on_record(ctx, ref, record, "a restore from a backup, done as a test,")], []


def caching(ctx, _ref, files, _host):
    cache = (ctx.profile.get("cloud") or {}).get("cache") or {}
    choice, decision = cache.get("choice"), cache.get("decision")
    if not choice:
        return NOT_MET, ["the profile does not say whether the product has a cache or needs one"], \
            ["a decision, from measurements, on whether anything needs a cache"]
    written = bool(decision) and in_tree(decision, files)
    if choice == NONE:
        if written:
            return MET, ["the project decided it needs no cache; the reason is in %s" % decision], []
        return NOT_MET, ["the profile says the product has no cache, and no decision record on the %s branch says why"
                         % ctx.main], ["the measurement behind having no cache, written down as a decision record"]
    evidence = ["the product has a cache: %s" % choice]
    evidence.append("the reason is in %s" % decision if written else "no decision record says why")
    return MET, evidence, []


def security(ctx, ref, files, host):
    review = (ctx.profile.get("cloud") or {}).get("security_review")
    risk = ctx.profile["code_home"]["review"]["risk_paths"]
    evidence, missing = [], []
    if review and in_tree(review, files):
        evidence.append(on_record(ctx, ref, review, "a security review"))
    elif review:
        evidence.append("the profile names %s as the record of a security review, and it is not on the %s branch"
                        % (review, ctx.main))
        missing.append("the security review the profile names")
    else:
        evidence.append("the profile names no record of a security review")
        missing.append("a security review of the system as it stands, written down in the project")
    if risk:
        evidence.append("risk paths that always get a reviewer of their own: %d" % len(risk))
    else:
        evidence.append("no risk paths are set, so no part of the code always gets a reviewer of its own")
        missing.append("risk paths in the profile: where stored data, signing in and money are handled")
    if host["scanning"] is None:
        evidence.append("the code host's own safety features could not be read: they show only to an owner of the "
                        "repository, and only when the host answers")
    for key, status in sorted((host["scanning"] or {}).items()):
        evidence.append("on the code host, %s is %s" % (SCANNING_WORDS[key], "on" if status == "enabled" else "off"))
    return (NOT_MET if missing else MET), evidence, missing


CHECKS = {"code_review": code_review, "tests": tests, "automated_checks": automated_checks, "deploy": deploy,
          "monitoring": monitoring, "backups": backups, "caching": caching, "security": security}


# --- the answer -----------------------------------------------------------------

def look(ctx):
    """(ref, rows): the ref the files were read from, and every rung in the
    ladder's order as {"rung", "status", "evidence", "missing"}. `missing` is
    what would make a rung that is not met, met."""
    ref, files = main_tree(ctx)
    host = host_rules(ctx)
    rows = []
    for rung in RUNGS:
        status, evidence, missing = CHECKS[rung](ctx, ref, files, host)
        rows.append({"rung": rung, "status": status, "evidence": evidence, "missing": missing})
    return ref, rows


def ladder(ctx):
    """Where the project stands: one row for each rung, lowest first."""
    return look(ctx)[1]


def report(ctx):
    ref, rows = look(ctx)
    return {"ok": True, "rungs": rows,
            # The lowest rung that is not met: what the manager settles, or proposes, first.
            "next": next((r["rung"] for r in rows if r["status"] != MET), None),
            "files_from": ref}


def cmd_health(ctx, _args):
    out(ctx.answer(report(ctx)))
