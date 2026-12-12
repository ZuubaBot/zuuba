#!/usr/bin/env python3
"""release: the four commands a release needs, for one stack.

The stack: container services behind a load balancer (Amazon ECS, images in
ECR), functions (AWS Lambda), settings in Parameter Store, released from this
machine or by the code host's own automation (a GitHub Actions workflow that
runs this same file). Everything that is one project's own is read from the
pack's configuration file, .zuuba/go-live.json, as the commit being released
has it.

  start   --commit C [--base B] [--via machine|code-host] [--dry-run]
          Release exactly commit C and return only when it has landed or
          failed. Last line of stdout, and the exit status:
            LANDED <commit> ...                 0
            REFUSED, nothing changed: <why>     3
            FAILED: <why>                       1   production may be part old, part new
  running Print the commit production runs, and nothing else. Exit 1 when it
          cannot tell for certain.
  health  Exit 0 when production is healthy, 1 when it is not or cannot be read.
  undo    --commit C [--dry-run]
          Put production back on commit C. Applies no change to stored data.
  check   Read the configuration and say what is missing. Changes nothing.
  status  What the last start or undo on this machine did: running, exited,
          killed or died.

The rules this file keeps, each with its why, are in README.md beside it.
"""

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import golive as g  # noqa: E402
from golive import Failure, Refusal, say  # noqa: E402

TEXT, TEXTS, TEXT_MAP, NUMBER, OBJECT = g.TEXT, g.TEXTS, g.TEXT_MAP, g.NUMBER, g.OBJECT
PARTS = lambda v: isinstance(v, list) and len(v) > 0   # noqa: E731
MINUTES = {"rollout": 20, "data_change": 30, "function": 10, "run": 90}


def release_config(cfg):
    """The `release` section, checked. Returns it with defaults filled in."""
    rel, errors = cfg.get("release"), []
    if rel is None:
        raise Refusal("the pack configuration has no `release` section")
    g.check_keys(rel, "release", {
        "region": TEXT, "main_branch": TEXT, "branch": TEXT, "cluster": TEXT, "image_tag_prefix": TEXT,
        "image_platform": TEXT, "parts": PARTS,
    }, {"via": lambda v: v in ("machine", "code-host"), "workflow": TEXT, "minutes": OBJECT, "settings": OBJECT,
        "health": OBJECT}, errors)
    g.check_keys(rel.get("minutes", {}), "release.minutes", {}, {k: NUMBER for k in MINUTES}, errors)
    if "settings" in rel:
        g.check_keys(rel["settings"], "release.settings", {"names_file": TEXT, "parameter_path": TEXT},
                     {"kept_elsewhere": TEXTS}, errors)
    g.check_keys(rel.get("health", {}), "release.health", {}, {"urls": TEXTS}, errors)
    names = []
    for i, part in enumerate(rel.get("parts") if isinstance(rel.get("parts"), list) else []):
        where = "release.parts[%d]" % i
        kind = part.get("kind") if isinstance(part, dict) else None
        if kind == "service":
            g.check_keys(part, where, {
                "name": TEXT, "kind": TEXT, "paths": TEXTS, "service": TEXT, "container": TEXT, "repository": TEXT,
                "dockerfile": TEXT, "task_definition": TEXT,
            }, {"context": TEXT, "after": TEXTS, "build_args": TEXT_MAP, "build_args_from_parameters": TEXT_MAP,
                "optional_build_args_from_parameters": TEXT_MAP, "data_change": OBJECT}, errors)
            if isinstance(part.get("data_change"), dict):
                g.check_keys(part["data_change"], where + ".data_change", {"task_definition": TEXT, "container": TEXT},
                             {"guard": TEXT, "capacity_provider": TEXT}, errors)
        elif kind == "functions":
            g.check_keys(part, where, {"name": TEXT, "kind": TEXT, "paths": TEXTS,
                                       "functions": PARTS}, {"after": TEXTS}, errors)
            for j, fn in enumerate(part.get("functions") if isinstance(part.get("functions"), list) else []):
                g.check_keys(fn, "%s.functions[%d]" % (where, j), {"name": TEXT, "package": TEXT}, {}, errors)
        else:
            errors.append("%s.kind must be service or functions" % where)
            continue
        names.append(part.get("name"))
    if len(set(names)) != len(names):
        errors.append("release.parts: two parts share a name")
    for part in rel.get("parts") if isinstance(rel.get("parts"), list) else []:
        for other in (part.get("after") or []) if isinstance(part, dict) else []:
            if other not in names:
                errors.append("release.parts: %s comes after %s, which is not a part" % (part.get("name"), other))
    if errors:
        raise Refusal("the pack configuration is not usable: " + "; ".join(errors))
    rel = dict(rel, minutes=dict(MINUTES, **rel.get("minutes", {})))
    rel.setdefault("via", "machine")
    return rel


def services(rel):
    return [p for p in rel["parts"] if p["kind"] == "service"]


def touches(part, files):
    """Whether a set of changed paths makes this part stale. A change to the
    pack's own configuration changes how every part is built, so it counts for
    every part."""
    return any(path == g.CONFIG or g.matches(path, part["paths"]) for path in files)


def ordered(parts):
    """The parts in an order that puts each one after the parts it names."""
    done, out, left = set(), [], list(parts)
    here = {p["name"] for p in parts}
    while left:
        ready = [p for p in left if all(a in done or a not in here for a in p.get("after", []))]
        if not ready:
            raise Refusal("release.parts: the `after` settings go round in a circle")
        for p in ready:
            out.append(p)
            done.add(p["name"])
            left.remove(p)
    return out


# --- the cloud's command-line client ---------------------------------------

class Cloud:
    def __init__(self, out, rel):
        self.out, self.rel = out, rel
        self.tail = ["--region", rel["region"], "--output", "json", "--no-cli-pager"]
        self._account = None

    def ask(self, *args, why="could not ask the cloud"):
        return self.out.read_json(["aws"] + list(args) + self.tail, why=why)

    def do(self, what, *args):
        p = self.out.change(what, ["aws"] + list(args) + self.tail, show=False)
        if p is None:
            return None
        try:
            return json.loads(p.stdout) if p.stdout.strip() else {}
        except ValueError:
            raise Failure("%s: the cloud did not answer in JSON" % what)

    def account(self):
        if self._account is None:
            self._account = self.ask("sts", "get-caller-identity", why="no access to the cloud account").get("Account")
            if not self._account:
                raise Failure("the cloud did not say which account this is")
        return self._account

    def registry(self):
        return "%s.dkr.ecr.%s.amazonaws.com" % (self.account(), self.rel["region"])

    def service(self, part):
        got = self.ask("ecs", "describe-services", "--cluster", self.rel["cluster"], "--services", part["service"],
                       why="could not read service %s" % part["service"])
        if got.get("failures") or not got.get("services"):
            raise Failure("service %s was not found in cluster %s" % (part["service"], self.rel["cluster"]))
        return got["services"][0]

    def image_of(self, task_definition, container):
        got = self.ask("ecs", "describe-task-definition", "--task-definition", task_definition)
        for c in (got.get("taskDefinition") or {}).get("containerDefinitions") or []:
            if c.get("name") == container:
                return c.get("image") or ""
        raise Failure("task definition %s has no container named %s" % (task_definition, container))

    def function_state(self, name):
        return self.ask("lambda", "get-function-configuration", "--function-name", name,
                              why="could not read function %s" % name)

    def has_image(self, repository, tag):
        """Whether the registry holds this tag. A failed call reads as no:
        the caller builds, or stops, and never assumes."""
        p = self.out.read(["aws", "ecr", "describe-images", "--repository-name", repository,
                           "--image-ids", "imageTag=" + tag] + self.tail)
        try:
            return p.returncode == 0 and bool(json.loads(p.stdout or "{}").get("imageDetails"))
        except ValueError:
            return False


# --- what production runs ---------------------------------------------------

def fetch(repo, rel):
    """Bring this machine's copy of the main branch and the release branch up
    to date. Without it every answer below is about an old copy."""
    refs = ["+refs/heads/%s:refs/remotes/origin/%s" % (b, b) for b in (rel["main_branch"], rel["branch"])]
    p = g.git(repo, "fetch", "--quiet", "origin", *refs, check=False)
    if p.returncode != 0:
        raise Failure("could not fetch %s and %s from the code host: %s"
                      % (rel["main_branch"], rel["branch"], g.last_lines(p.stderr)))


def live_commit(cloud, repo, rel, part):
    """The commit one service serves. Raises on anything short of certain."""
    svc = cloud.service(part)
    deployments = svc.get("deployments") or []
    # In the middle of a release the newest task definition is where the
    # service is heading, not what serves.
    if len(deployments) != 1 or deployments[0].get("rolloutState") != "COMPLETED":
        states = [(d.get("status"), d.get("rolloutState")) for d in deployments]
        raise Failure("service %s is not settled on one version (%s): a release is under way, or the service "
                      "does not use rolling updates. Wait for it to settle" % (part["service"], states))
    image = cloud.image_of(deployments[0]["taskDefinition"], part["container"])
    m = re.search(r":%s([0-9a-f]{7,40})$" % re.escape(rel["image_tag_prefix"]), image)
    if not m:
        raise Failure("service %s runs an image whose tag names no commit (it must end %s<commit>)"
                      % (part["service"], rel["image_tag_prefix"]))
    p = g.git(repo, "rev-parse", "--verify", "-q", m.group(1) + "^{commit}", check=False)
    if p.returncode != 0:
        raise Failure("service %s runs commit %s, which this checkout does not have" % (part["service"], m.group(1)))
    return p.stdout.strip()


def production_runs(cloud, repo, rel, note=say):
    """The commit production runs: the one a release starts from.

    The release branch says what was last released, and the live images say
    whether that is true. A part is behind only when its own paths changed
    between its image and the branch: a part a release did not touch stays on
    an older image on purpose. When a part is behind, the answer is the commit
    the behind parts share, so that nothing unreleased is left out."""
    prod = g.git(repo, "rev-parse", "--verify", "-q", "refs/remotes/origin/%s^{commit}" % rel["branch"], check=False)
    if prod.returncode != 0:
        raise Failure("the release branch %s is not on the code host: create it at the commit production runs now"
                      % rel["branch"])
    prod = prod.stdout.strip()
    if not services(rel):
        raise Failure("no part of this project is a service: this pack reads what runs from a service's image")
    behind = []
    for part in services(rel):
        sha = live_commit(cloud, repo, rel, part)
        if sha == prod:
            note("%s: runs the release branch's commit" % part["name"])
            continue
        shared = g.git(repo, "merge-base", sha, prod, check=False)
        if shared.returncode != 0:
            raise Failure("%s runs %s, which shares no history with the release branch" % (part["name"], sha[:12]))
        shared = shared.stdout.strip()
        if touches(part, g.changed(repo, shared, prod)):
            behind.append(shared)
            note("%s: BEHIND. It runs %s, and its paths changed since" % (part["name"], sha[:12]))
        else:
            note("%s: runs %s, current: none of its paths changed since" % (part["name"], sha[:12]))
    base = prod
    for sha in behind:
        base = g.git(repo, "merge-base", base, sha).stdout.strip()
    if base != prod:
        note("the release branch (%s) is ahead of what runs: production runs %s" % (prod[:12], base[:12]))
    return base


# --- the steps of a release -------------------------------------------------

def render(text, account, container, image, where):
    """A task definition with the account and the image put in. Refused when
    a container would be left with no image: such a task never starts."""
    try:
        doc = json.loads(text.replace("${AWS_ACCOUNT_ID}", account))
    except ValueError as err:
        raise Refusal("%s is not valid JSON: %s" % (where, err))
    found = [c for c in doc.get("containerDefinitions") or [] if c.get("name") == container]
    if not found:
        raise Refusal("%s has no container named %s" % (where, container))
    found[0]["image"] = image
    unset = [c.get("name") for c in doc["containerDefinitions"] if not c.get("image") or c["image"] == "PLACEHOLDER"]
    if unset:
        raise Refusal("%s: no image for %s" % (where, ", ".join(unset)))
    return doc


class Release:
    """One run of start or undo: what is being put out, from which files."""

    def __init__(self, out, repo, rel, commit, work):
        self.out, self.repo, self.rel, self.commit, self.work = out, repo, rel, commit, work
        self.cloud = Cloud(out, rel)
        self.tree = os.path.join(work, "tree")
        self.notes = []

    def tag(self):
        return self.rel["image_tag_prefix"] + self.commit

    def image(self, part):
        return "%s/%s:%s" % (self.cloud.registry(), part["repository"], self.tag())

    def template(self, path, container, image):
        full = os.path.join(self.tree, path)
        if not os.path.isfile(full):
            raise Refusal("commit %s has no %s" % (self.commit[:12], path))
        with open(full) as fh:
            return render(fh.read(), self.cloud.account(), container, image, path)

    def register(self, what, doc):
        path = os.path.join(self.work, "task-%d.json" % len(os.listdir(self.work)))
        with open(path, "w") as fh:
            json.dump(doc, fh)
        got = self.cloud.do("register %s" % what, "ecs", "register-task-definition", "--cli-input-json", "file://" + path)
        if got is None:
            return "(a new task definition)"
        arn = (got.get("taskDefinition") or {}).get("taskDefinitionArn")
        if not arn:
            raise Failure("%s: the cloud returned no task definition" % what)
        return arn

    # -- images --

    def sign_in_to_registry(self):
        """The registry's password goes from one command's output straight
        into the other's input. It is never an argument, a variable or a line
        of output."""
        if self.out.dry:
            say("would: sign in to the image registry")
            return
        say("now: sign in to the image registry")
        registry = self.cloud.registry()
        ask = subprocess.Popen(["aws", "ecr", "get-login-password", "--region", self.rel["region"]],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.out.env)
        login = subprocess.Popen(["docker", "login", "--username", "AWS", "--password-stdin", registry],
                                 stdin=ask.stdout, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=self.out.env)
        ask.stdout.close()
        _, err = login.communicate()
        if ask.wait() != 0 or login.returncode != 0:
            raise Failure("could not sign in to the image registry: %s" % g.last_lines((err or b"").decode()))

    def parameter(self, name, optional):
        p = self.out.read(["aws", "ssm", "get-parameter", "--name", name, "--with-decryption"] + self.cloud.tail)
        try:
            value = json.loads(p.stdout)["Parameter"]["Value"] if p.returncode == 0 else None
        except (ValueError, KeyError, TypeError):
            value = None
        if value is None and not optional:
            raise Refusal("the build needs the setting %s, and it could not be read" % name)
        return value

    def build_arguments(self, part):
        """The build's arguments. A value read from the settings store is
        handed over through the environment, by name only: an argument's
        value can be seen by every user of the machine."""
        argv, env = [], dict(self.out.env)
        for name, value in sorted((part.get("build_args") or {}).items()):
            argv += ["--build-arg", "%s=%s" % (name, value.replace("{commit}", self.commit))]
        for key, optional in (("build_args_from_parameters", False), ("optional_build_args_from_parameters", True)):
            for name, parameter in sorted((part.get(key) or {}).items()):
                value = self.parameter(parameter, optional)
                if value is None:
                    say("note: optional setting %s is not set; %s is built with it empty" % (parameter, part["name"]))
                    value = ""
                argv += ["--build-arg", name]
                env[name] = value
        return argv, env

    def build(self, part):
        args, env = self.build_arguments(part)
        image = self.image(part)
        self.out.change("build and push the %s image for commit %s" % (part["name"], self.commit[:12]), [
            "docker", "buildx", "build", "--platform", self.rel["image_platform"]] + args + [
            "-t", image, "-f", os.path.join(self.tree, part["dockerfile"]), "--push",
            os.path.join(self.tree, part.get("context", "."))], env=env)
        # Ask the registry. A build has been seen to exit 0 after a step inside it failed.
        if not self.out.dry and not self.cloud.has_image(part["repository"], self.tag()):
            raise Failure("the %s build ended without an error, but the registry does not hold %s:%s"
                          % (part["name"], part["repository"], self.tag()))
        return image

    # -- stored data --

    def change_stored_data(self, part, image):
        dc = part["data_change"]
        doc = self.template(dc["task_definition"], dc["container"], image)
        arn = self.register("the stored-data step of %s" % part["name"], doc)
        net = self.cloud.service(part).get("networkConfiguration")
        if not net:
            raise Failure("service %s has no network settings to run the stored-data step with" % part["service"])
        got = self.cloud.do(
            "run the stored-data step of %s, before any new code serves" % part["name"],
            "ecs", "run-task", "--cluster", self.rel["cluster"], "--task-definition", arn,
            "--capacity-provider-strategy", "capacityProvider=%s,weight=1" % dc.get("capacity_provider", "FARGATE"),
            "--network-configuration", json.dumps(net))
        if got is None:
            return
        if got.get("failures") or not got.get("tasks"):
            raise Failure("the stored-data step did not start: %s" % json.dumps(got.get("failures") or "no task"))
        task = got["tasks"][0]["taskArn"]
        limit = time.time() + self.rel["minutes"]["data_change"] * 60
        while True:
            seen = self.cloud.ask("ecs", "describe-tasks", "--cluster", self.rel["cluster"], "--tasks", task)
            row = (seen.get("tasks") or [{}])[0]
            if row.get("lastStatus") == "STOPPED":
                break
            if time.time() > limit:
                raise Failure("the stored-data step is still running after %s minutes. It was left running: "
                              "look at task %s before doing anything else"
                              % (self.rel["minutes"]["data_change"], task.rsplit("/", 1)[-1]))
            time.sleep(g.poll_seconds(6))
        cont = next((c for c in row.get("containers") or [] if c.get("name") == dc["container"]), {})
        # No exit code means the container never ran: that is a failure, never a zero.
        if cont.get("exitCode") != 0 or isinstance(cont.get("exitCode"), bool):
            raise Failure("the stored-data step failed (exit %s; %s). The new code was NOT put out"
                          % (cont.get("exitCode", "none"), row.get("stoppedReason") or cont.get("reason") or row.get("stopCode")))
        self.notes.append("stored data: applied by %s" % part["name"])

    # -- services --

    def roll_out(self, part, image):
        arn = self.register("the %s task definition" % part["name"], self.template(part["task_definition"], part["container"], image))
        got = self.cloud.do("point service %s at the new version" % part["service"], "ecs", "update-service",
                            "--cluster", self.rel["cluster"], "--service", part["service"], "--task-definition", arn)
        if got is None:
            return
        self.settle(part, arn)

    def settle(self, part, arn):
        """Wait until the service serves the version it was pointed at.

        "Steady" alone is not enough. When the new tasks fail to start, a
        service set to roll back goes steady again on the OLD version, and a
        wait that only asks for steady would call that a success."""
        limit = time.time() + self.rel["minutes"]["rollout"] * 60
        while True:
            svc = self.cloud.service(part)
            deployments = svc.get("deployments") or []
            primary = [d for d in deployments if d.get("status") == "PRIMARY"]
            brief = [(d.get("status"), d.get("rolloutState"), str(d.get("taskDefinition", "")).rsplit("/", 1)[-1])
                     for d in deployments]
            if len(primary) == 1:
                if primary[0].get("taskDefinition") != arn:
                    raise Failure("service %s went back to its old version: the new one did not start (%s)"
                                  % (part["service"], brief))
                if primary[0].get("rolloutState") == "FAILED":
                    raise Failure("service %s could not start the new version (%s)" % (part["service"], brief))
                if (len(deployments) == 1 and primary[0].get("rolloutState") == "COMPLETED"
                        and svc.get("runningCount") == svc.get("desiredCount")):
                    say("%s serves the new version" % part["service"])
                    return
            if time.time() > limit:
                raise Failure("service %s had not settled on the new version after %s minutes (%s)"
                              % (part["service"], self.rel["minutes"]["rollout"], brief))
            time.sleep(g.poll_seconds(10))

    # -- functions --

    def put_out_functions(self, part):
        for fn in part["functions"]:
            zip_path = os.path.join(self.work, "%s.zip" % re.sub(r"[^A-Za-z0-9_.-]", "_", fn["name"]))
            command = fn["package"].replace("{out}", shlex.quote(zip_path))
            if self.out.dry:
                say("would: package function %s from commit %s (%s)" % (fn["name"], self.commit[:12], fn["package"]))
            else:
                say("now: package function %s from commit %s" % (fn["name"], self.commit[:12]))
                p = subprocess.run(command, shell=True, cwd=self.tree, env=dict(self.out.env, GOLIVE_COMMIT=self.commit))
                if p.returncode != 0 or not os.path.isfile(zip_path) or os.path.getsize(zip_path) == 0:
                    raise Failure("packaging function %s failed (exit %d), or it wrote no package" % (fn["name"], p.returncode))
            got = self.cloud.do("update the code of function %s" % fn["name"], "lambda", "update-function-code",
                                "--function-name", fn["name"], "--zip-file", "fileb://" + zip_path)
            if got is None:
                continue
            limit = time.time() + self.rel["minutes"]["function"] * 60
            while True:
                state = self.cloud.function_state(fn["name"])
                if state.get("LastUpdateStatus") == "Successful":
                    break
                if state.get("LastUpdateStatus") == "Failed":
                    raise Failure("function %s did not take the new code: %s"
                                  % (fn["name"], state.get("LastUpdateStatusReason") or "no reason given"))
                if time.time() > limit:
                    raise Failure("function %s was still updating after %s minutes" % (fn["name"], self.rel["minutes"]["function"]))
                time.sleep(g.poll_seconds(5))
            say("function %s runs the new code" % fn["name"])


# --- refusals: everything looked at before anything is changed -------------

def other_release_under_way(out, rel):
    """A release the code host is running or has queued. Two releases at once
    fight over the same services and functions."""
    if not rel.get("workflow"):
        return
    got = out.read(["gh", "run", "list", "--workflow", rel["workflow"], "--limit", "20",
                    "--json", "databaseId,status,headSha,url"])
    try:
        runs = json.loads(got.stdout) if got.returncode == 0 else None
    except ValueError:
        runs = None
    if not isinstance(runs, list):
        raise Refusal("could not ask the code host whether another release is under way: %s" % g.last_lines(got.stderr))
    busy = [r for r in runs if r.get("status") != "completed"]
    if busy:
        raise Refusal("another release is under way on the code host (%s). Wait for it, or cancel it there"
                      % ", ".join(str(r.get("url") or r.get("databaseId")) for r in busy))


def settings_missing(cloud, repo, rel, commit):
    """Refuse a release whose code names a setting production does not have.
    Only names are read from the settings store, never a value."""
    conf = rel.get("settings")
    if not conf:
        return
    text = g.show(repo, commit, conf["names_file"])
    if text is None:
        raise Refusal("commit %s has no %s to read the settings' names from" % (commit[:12], conf["names_file"]))
    wanted = set(re.findall(r"(?m)^([A-Z][A-Z0-9_]*)=", text)) - set(conf.get("kept_elsewhere") or [])
    got = cloud.ask("ssm", "describe-parameters", "--parameter-filters",
                    "Key=Path,Option=Recursive,Values=%s" % conf["parameter_path"],
                    why="could not list the settings production has")
    have = {str(p.get("Name", "")).rsplit("/", 1)[-1] for p in got.get("Parameters") or []}
    if not have:
        raise Refusal("no setting was found under %s: the wrong account, region or path?" % conf["parameter_path"])
    missing = sorted(wanted - have)
    if missing:
        raise Refusal("production lacks %d setting(s) this commit names in %s: %s. Add them under %s, or list a "
                      "name under release.settings.kept_elsewhere when it is set another way"
                      % (len(missing), conf["names_file"], ", ".join(missing), conf["parameter_path"]))


def machine_can_build(out):
    for argv, what in ((["docker", "info"], "the container builder is not running on this machine"),
                       (["docker", "buildx", "version"], "the container builder lacks buildx")):
        if out.read(argv).returncode != 0:
            raise Refusal(what)


def look_before(run, scope, undo=False):
    """What can be checked about the parts before anything is changed."""
    for part in scope:
        if part["kind"] == "service":
            run.template(part["task_definition"], part["container"], run.image(part))
            run.build_arguments(part)   # every setting the build needs can be read
            dc = part.get("data_change")
            if dc and not undo:
                run.template(dc["task_definition"], dc["container"], run.image(part))
                if dc.get("guard"):
                    # The change to stored data is applied while the OLD code still serves.
                    p = subprocess.run(dc["guard"], shell=True, cwd=run.tree, capture_output=True, text=True,
                                       env=dict(run.out.env, GOLIVE_COMMIT=run.commit))
                    if p.returncode != 0:
                        raise Refusal("the project's own check on changes to stored data said no: %s"
                                      % g.last_lines(p.stdout + "\n" + p.stderr))
        else:
            for fn in part["functions"]:
                run.cloud.function_state(fn["name"])
    if any(p["kind"] == "service" for p in scope):
        machine_can_build(run.out)


# --- start ------------------------------------------------------------------

def release_parts(run, scope, undo=False):
    """Put out each part in turn. The first failure ends the run: a part that
    comes after a failed one is never started."""
    if any(p["kind"] == "service" for p in scope):
        run.sign_in_to_registry()
    for i, part in enumerate(scope):
        try:
            if part["kind"] == "service":
                if undo and run.cloud.has_image(part["repository"], run.tag()):
                    say("%s: the registry still holds the image for %s; using it" % (part["name"], run.commit[:12]))
                    image = run.image(part)
                else:
                    image = run.build(part)
                if part.get("data_change") and not undo:
                    run.change_stored_data(part, image)
                run.roll_out(part, image)
            else:
                run.put_out_functions(part)
        except (Failure, Refusal) as why:
            rest = [p["name"] for p in scope[i + 1:]]
            raise Failure("%s: %s. Not started: %s" % (part["name"], why, ", ".join(rest) or "nothing else"))


def newest_run(out, rel):
    rows = out.read_json(["gh", "run", "list", "--workflow", rel["workflow"], "--limit", "1", "--json", "databaseId"])
    return max([r.get("databaseId") or 0 for r in rows] or [0]) if isinstance(rows, list) else 0


def through_the_code_host(run, base, before):
    """Have the code host run the release, and wait for its answer. `before`
    is the newest run that existed before this one was asked for."""
    rel, out, commit = run.rel, run.out, run.commit
    p = out.change("ask the code host to run %s on %s for commit %s" % (rel["workflow"], rel["branch"], commit[:12]),
                   ["gh", "workflow", "run", rel["workflow"], "--ref", rel["branch"],
                    "-f", "commit=" + commit, "-f", "base=" + base], show=False)
    if p is None:
        say("would: wait for that run, then read what production runs")
        return
    m = re.search(r"/actions/runs/(\d+)", p.stdout or "")
    run_id = m.group(1) if m else None
    tries = 0
    while run_id is None:
        # The code host does not always say which run it made. Take the newest
        # run for this commit that was not there before.
        rows = out.read_json(["gh", "run", "list", "--workflow", rel["workflow"], "--branch", rel["branch"],
                              "--commit", commit, "--limit", "10", "--json", "databaseId,headSha"])
        new = [r["databaseId"] for r in rows if r.get("databaseId", 0) > before] if isinstance(rows, list) else []
        if new:
            run_id = str(max(new))
            break
        tries += 1
        if tries > 10:
            raise Failure("the code host took the request but no run appeared. Look for it there before trying again")
        time.sleep(g.poll_seconds(3))
    say("the code host's run is %s" % run_id)
    limit = time.time() + rel["minutes"]["run"] * 60
    while True:
        seen = out.read_json(["gh", "run", "view", run_id, "--json", "status,conclusion,headSha,url"])
        if seen.get("status") == "completed":
            break
        if time.time() > limit:
            raise Failure("the code host's run %s had not finished after %s minutes. It was left running"
                          % (seen.get("url") or run_id, rel["minutes"]["run"]))
        time.sleep(g.poll_seconds(15))
    if seen.get("headSha") != commit:
        raise Failure("the code host ran commit %s, not %s (%s)" % (str(seen.get("headSha"))[:12], commit[:12], seen.get("url")))
    if seen.get("conclusion") != "success":
        raise Failure("the code host's run ended %s: %s" % (seen.get("conclusion"), seen.get("url") or run_id))


def cmd_start(args):
    repo = g.find_repo()
    commit = g.commit_of(repo, args.commit, "--commit")
    text = g.show(repo, commit, g.CONFIG)
    if text is None:
        raise Refusal("commit %s has no %s" % (commit[:12], g.CONFIG))
    cfg = g.load_config(repo, text=text)
    rel = release_config(cfg)
    via = args.via or rel["via"]
    if via == "code-host" and not rel.get("workflow"):
        raise Refusal("releasing through the code host needs release.workflow")
    out = g.Outside(dry=args.dry_run)
    state = g.state_dir(cfg)
    lock = g.only_one(os.path.join(state, "release.lock"))

    def body():
        fetch_or_refuse(repo, rel)
        main_ref = "refs/remotes/origin/" + rel["main_branch"]
        if not g.is_ancestor(repo, commit, main_ref):
            raise Refusal("commit %s is not on %s: only a commit that has landed can be released"
                          % (commit[:12], rel["main_branch"]))
        cloud = Cloud(out, rel)
        base = refuse_if_unsure(lambda: production_runs(cloud, repo, rel))
        if args.base and g.commit_of(repo, args.base, "--base") != base:
            raise Refusal("production runs %s, not the base %s this release was worked out from: someone else "
                          "released in between" % (base[:12], args.base[:12]))
        branch_at = g.git(repo, "rev-parse", "refs/remotes/origin/" + rel["branch"]).stdout.strip()
        if args.on_runner:
            if branch_at != commit:
                raise Refusal("the release branch is at %s, not at the commit this run was asked for" % branch_at[:12])
        elif not g.is_ancestor(repo, branch_at, commit):
            raise Refusal("history does not line up: the release branch %s (%s) is not behind commit %s. Someone "
                          "pushed to it, or the main branch was rewritten" % (rel["branch"], branch_at[:12], commit[:12]))
        if not g.is_ancestor(repo, base, commit):
            raise Refusal("production runs %s, which commit %s does not contain. Going back is `undo`"
                          % (base[:12], commit[:12]))
        if not args.on_runner:   # on the code host's runner, the run under way is this one
            refuse_if_unsure(lambda: other_release_under_way(out, rel))
        scope = ordered([p for p in rel["parts"] if touches(p, g.changed(repo, base, commit))])
        say("commit %s since %s: %s" % (commit[:12], base[:12], ", ".join(p["name"] for p in scope) or "no part changed"))
        refuse_if_unsure(lambda: settings_missing(cloud, repo, rel, commit) if scope else None)

        work = tempfile.mkdtemp(prefix="go-live-")
        try:
            run = Release(out, repo, rel, commit, work)
            if via == "code-host" and not args.on_runner:
                if g.show(repo, commit, ".github/workflows/" + rel["workflow"]) is None:
                    raise Refusal("commit %s has no .github/workflows/%s for the code host to run" % (commit[:12], rel["workflow"]))
                if out.read(["gh", "auth", "status"]).returncode != 0:
                    raise Refusal("this machine is not signed in to the code host")
                before = refuse_if_unsure(lambda: newest_run(out, rel))
            else:
                g.export(repo, commit, run.tree)
                refuse_if_unsure(lambda: look_before(run, scope))

            # Everything above only looked. From here on things change.
            if not args.on_runner and branch_at != commit:
                try:
                    out.change("move the release branch %s to %s" % (rel["branch"], commit[:12]),
                               ["git", "-C", repo, "push", "--quiet", "origin", "%s:refs/heads/%s" % (commit, rel["branch"])],
                               show=False)
                except Failure as why:
                    raise Refusal("the release branch could not be moved, so nothing was released: %s" % why)
            if via == "code-host" and not args.on_runner:
                through_the_code_host(run, base, before)
            else:
                release_parts(run, scope)
            if out.dry:
                g.answer("DRY RUN, nothing changed: would release %s since %s: %s"
                         % (commit, base, ", ".join(p["name"] for p in scope) or "no part"))
                return g.OK
            # Never take the steps' word for it: read what production runs now.
            if not args.on_runner:
                fetch(repo, rel)
            landed = production_runs(cloud, repo, rel)
            if landed != commit:
                raise Failure("the steps ended without an error, but production runs %s, not %s" % (landed[:12], commit[:12]))
            data = "; ".join(run.notes) or "stored data: no step ran"
            g.answer("LANDED %s: %s; %s" % (commit, ", ".join(p["name"] for p in scope) or "no part changed", data))
            return g.OK
        finally:
            shutil.rmtree(work, ignore_errors=True)

    try:
        if args.dry_run:
            return body()
        return g.recorded(os.path.join(state, "release.state"), "start %s" % commit, lambda: g.main(body))
    finally:
        lock.close()


def fetch_or_refuse(repo, rel):
    try:
        fetch(repo, rel)
    except Failure as why:
        raise Refusal(str(why))


def refuse_if_unsure(look):
    """Before anything has changed, 'could not tell' is a refusal."""
    try:
        return look()
    except Failure as why:
        raise Refusal(str(why))


# --- running, health, undo, check, status -----------------------------------

def cmd_running(_args):
    repo = g.find_repo()
    rel = release_config(g.load_config(repo))
    out = g.Outside()
    try:
        fetch(repo, rel)
        g.answer(production_runs(Cloud(out, rel), repo, rel))
        return g.OK
    except (Failure, Refusal) as why:
        # Nothing on stdout: a reader must never take a guess for the commit.
        say("cannot tell what production runs: %s" % why)
        return g.FAILED


def cmd_health(_args):
    repo = g.find_repo()
    rel = release_config(g.load_config(repo))
    cloud = Cloud(g.Outside(), rel)
    bad = []

    def check(name, look):
        try:
            why = look()
        except Failure as err:
            why = "could not tell: %s" % err
        say("%s: %s" % (name, why or "healthy"))
        if why:
            bad.append("%s: %s" % (name, why))

    def service(part):
        svc = cloud.service(part)
        deployments = svc.get("deployments") or []
        if len(deployments) != 1 or deployments[0].get("rolloutState") != "COMPLETED":
            return "not settled on one version"
        if not svc.get("desiredCount") or svc.get("runningCount") != svc.get("desiredCount"):
            return "%s of %s copies running" % (svc.get("runningCount"), svc.get("desiredCount"))
        for lb in svc.get("loadBalancers") or []:
            if not lb.get("targetGroupArn"):
                continue
            got = cloud.ask("elbv2", "describe-target-health", "--target-group-arn", lb["targetGroupArn"])
            states = [(t.get("TargetHealth") or {}).get("State") for t in got.get("TargetHealthDescriptions") or []]
            if "healthy" not in states or any(s in ("unhealthy", "unavailable", "unhealthy.draining") for s in states):
                return "the load balancer sees %s" % (sorted(set(states)) or "no copy at all")
        return None

    def function(name):
        state = cloud.function_state(name)
        if state.get("State") != "Active" or state.get("LastUpdateStatus") != "Successful":
            return "state %s, last update %s" % (state.get("State"), state.get("LastUpdateStatus"))
        return None

    def address(url):
        for attempt in (1, 2):
            try:
                with urllib.request.urlopen(url, timeout=10) as resp:
                    if 200 <= resp.status < 300:
                        return None
                    why = "answered %s" % resp.status
            except urllib.error.HTTPError as err:
                why = "answered %s" % err.code
            except Exception as err:   # any failure to answer is an unhealthy answer
                why = "did not answer (%s)" % type(err).__name__
            if attempt == 1:
                time.sleep(g.poll_seconds(3))
        return why

    for part in rel["parts"]:
        if part["kind"] == "service":
            check(part["name"], lambda p=part: service(p))
        else:
            for fn in part["functions"]:
                check(fn["name"], lambda n=fn["name"]: function(n))
    for url in (rel.get("health") or {}).get("urls") or []:
        check(url, lambda u=url: address(u))
    if bad:
        g.answer("NOT HEALTHY: " + "; ".join(bad))
        return g.FAILED
    g.answer("HEALTHY")
    return g.OK


def cmd_undo(args):
    """Put production back on an older commit. The old code is put back; a
    change to stored data is not undone, and no step for stored data runs."""
    repo = g.find_repo()
    cfg = g.load_config(repo)
    rel = release_config(cfg)
    target = g.commit_of(repo, args.commit, "--commit")
    out = g.Outside(dry=args.dry_run)
    state = g.state_dir(cfg)
    lock = g.only_one(os.path.join(state, "release.lock"))

    def body():
        fetch_or_refuse(repo, rel)
        cloud = Cloud(out, rel)
        runs = refuse_if_unsure(lambda: production_runs(cloud, repo, rel))
        if runs == target:
            raise Refusal("production already runs %s" % target[:12])
        if not g.is_ancestor(repo, target, runs):
            raise Refusal("commit %s is not behind what production runs (%s): undo only goes back" % (target[:12], runs[:12]))
        refuse_if_unsure(lambda: other_release_under_way(out, rel))
        # The parts are read from the configuration as it is now, and built from the old commit's files.
        scope = list(reversed(ordered([p for p in rel["parts"] if touches(p, g.changed(repo, target, runs))])))
        say("back to %s from %s: %s" % (target[:12], runs[:12], ", ".join(p["name"] for p in scope) or "no part differs"))
        work = tempfile.mkdtemp(prefix="go-live-")
        try:
            run = Release(out, repo, rel, target, work)
            g.export(repo, target, run.tree)
            refuse_if_unsure(lambda: look_before(run, scope, undo=True))
            release_parts(run, scope, undo=True)
            if out.dry:
                g.answer("DRY RUN, nothing changed: would put back %s: %s" % (target, ", ".join(p["name"] for p in scope) or "no part"))
                return g.OK
            now = production_runs(cloud, repo, rel)
            if now != target:
                raise Failure("the steps ended without an error, but production runs %s, not %s" % (now[:12], target[:12]))
            g.answer("UNDONE: production runs %s again: %s; stored data: not touched, and not undone"
                     % (target, ", ".join(p["name"] for p in scope) or "no part differed"))
            return g.OK
        finally:
            shutil.rmtree(work, ignore_errors=True)

    try:
        if args.dry_run:
            return body()
        return g.recorded(os.path.join(state, "release.state"), "undo %s" % target, lambda: g.main(body))
    finally:
        lock.close()


def covered(pattern, paths):
    return any(pattern == p or (p.endswith("/**") and pattern.startswith(p[:-2])) for p in paths)


def cmd_check(_args):
    """Read the configuration and the profile beside it, and say what does
    not fit. It asks the cloud nothing and changes nothing."""
    repo = g.find_repo()
    cfg = g.load_config(repo)
    rel = release_config(cfg)
    problems = []
    try:
        with open(os.path.join(repo, ".zuuba", "profile.json")) as fh:
            profile = json.load(fh)
    except (OSError, ValueError):
        profile = None
        say("no profile in this checkout to compare with")
    if profile:
        for mine, theirs, name in ((cfg["project"], (profile.get("project") or {}).get("slug"), "project"),
                                   (rel["region"], (profile.get("cloud") or {}).get("region"), "release.region"),
                                   (rel["main_branch"], (profile.get("code_home") or {}).get("main_branch"), "release.main_branch")):
            if theirs and mine != theirs:
                problems.append("%s is %s here and %s in the profile" % (name, mine, theirs))
        with_data = [path for p in services(rel) if p.get("data_change") for path in p["paths"]]
        for pattern in (profile.get("release") or {}).get("stored_data_paths") or []:
            if not covered(pattern, with_data):
                problems.append("the profile says %s changes stored data, but no part with a data_change has it in its paths: "
                                "such a change would be released with no step applied" % pattern)
    for tool in ["git", "aws"] + (["docker"] if services(rel) else []) + (["gh"] if rel.get("workflow") else []):
        if not shutil.which(tool):
            problems.append("%s is not installed on this machine" % tool)
    for line in problems:
        say("problem: %s" % line)
    here = os.path.relpath(os.path.abspath(__file__), repo)
    say("for the profile's release.commands:")
    say("  start:   python3 %s start --commit {commit} --base {base}" % here)
    say("  running: python3 %s running" % here)
    say("  health:  python3 %s health" % here)
    say("  undo:    python3 %s undo --commit {commit}" % here)
    g.answer("PROBLEMS: %d" % len(problems) if problems else "OK")
    return g.FAILED if problems else g.OK


def cmd_status(_args):
    repo = g.find_repo()
    cfg = g.load_config(repo)
    fields = g.read_state(os.path.join(g.state_dir(cfg), "release.state"))
    g.answer(" ".join("%s=%s" % (k, fields[k]) for k in ("state", "what", "code", "signal", "started", "finished") if k in fields))
    return g.OK


def parser():
    ap = argparse.ArgumentParser(prog="release.py", description="Release one commit, and say what production runs.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("--commit", required=True)
    s.add_argument("--base")
    s.add_argument("--via", choices=("machine", "code-host"))
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--on-runner", action="store_true", help=argparse.SUPPRESS)
    s.set_defaults(fn=cmd_start, guarded=True)
    u = sub.add_parser("undo")
    u.add_argument("--commit", required=True)
    u.add_argument("--dry-run", action="store_true")
    u.set_defaults(fn=cmd_undo, guarded=True)
    for name, fn in (("running", cmd_running), ("health", cmd_health), ("check", cmd_check), ("status", cmd_status)):
        sub.add_parser(name).set_defaults(fn=fn, guarded=False)
    return ap


if __name__ == "__main__":
    args = parser().parse_args()
    sys.exit(g.main(lambda: args.fn(args)))
