"""The release tool, against stand-ins.

Nothing here reaches a cloud account, a registry or a code host. `aws`,
`docker` and `gh` are small programs written into a folder that is first on
PATH: each logs its arguments and answers from one file, world.json. PATH holds
that folder and the system's own folders only, so a call the stand-ins do not
cover fails instead of finding a real client. The repository is a clone of a
bare origin made for each test.

  python3 -m unittest discover -s packs/go-live/release -p 'test_*.py'
"""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "release.py")
SECRET = "PASSWORD-NOT-TO-BE-SEEN"
SETTING = "value-not-to-be-seen"

FAKE_AWS = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "aws.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
W = os.path.join(d, "world.json")
world = json.load(open(W))
def save(): json.dump(world, open(W, "w"))
def flag(n): return args[args.index(n) + 1] if n in args else None
def out(v): print(json.dumps(v)); sys.exit(0)
def err(msg, code=254): sys.stderr.write("\nAn error occurred (%s)\n" % msg); sys.exit(code)
if os.environ.get("STUB_AWS_DOWN"): err("Unable to locate credentials", 253)
cmd = " ".join(args[:2])
if cmd == "sts get-caller-identity": out({"Account": world["account"]})
if cmd == "ecs describe-services":
    name = flag("--services")
    svc = world["services"].get(name)
    if svc is None: out({"services": [], "failures": [{"reason": "MISSING"}]})
    pend = svc.get("pending")
    if pend:
        old = svc["deployments"][0]
        if pend["polls"] > 0 or os.environ.get("STUB_STUCK") == name:
            pend["polls"] -= 1; save()
            shown = dict(svc, deployments=[dict(old, status="PRIMARY", taskDefinition=pend["td"], rolloutState="IN_PROGRESS"),
                                           dict(old, status="ACTIVE")])
            shown.pop("pending"); out({"services": [shown], "failures": []})
        if os.environ.get("STUB_ROLLBACK") != name:   # a rollback leaves the old version, steady
            svc["deployments"] = [dict(old, taskDefinition=pend["td"])]
        del svc["pending"]; save()
    out({"services": [svc], "failures": []})
if cmd == "ecs describe-task-definition": out({"taskDefinition": world["taskdefs"][flag("--task-definition")]})
if cmd == "ecs register-task-definition":
    doc = json.load(open(flag("--cli-input-json")[len("file://"):]))
    arn = "arn:aws:ecs:test:acct:task-definition/%s:%d" % (doc.get("family", "td"), len(world["taskdefs"]) + 1)
    world["taskdefs"][arn] = doc; save()
    out({"taskDefinition": {"taskDefinitionArn": arn}})
if cmd == "ecs update-service":
    world["services"][flag("--service")]["pending"] = {"td": flag("--task-definition"), "polls": 1}; save()
    out({"service": {}})
if cmd == "ecs run-task":
    if os.environ.get("STUB_TASK_NOSTART"): out({"tasks": [], "failures": [{"reason": "RESOURCE:MEMORY"}]})
    arn = "arn:aws:ecs:test:acct:task/demo/t%d" % (len(world["tasks"]) + 1)
    world["tasks"][arn] = {"polls": 1, "td": flag("--task-definition"), "net": json.loads(flag("--network-configuration"))}
    save(); out({"tasks": [{"taskArn": arn}], "failures": []})
if cmd == "ecs describe-tasks":
    t = world["tasks"][flag("--tasks")]
    if t["polls"] > 0:
        t["polls"] -= 1; save(); out({"tasks": [{"lastStatus": "RUNNING"}]})
    name = world["taskdefs"][t["td"]]["containerDefinitions"][0]["name"]
    if os.environ.get("STUB_TASK_NOEXIT"):
        out({"tasks": [{"lastStatus": "STOPPED", "stopCode": "TaskFailedToStart", "containers": [{"name": name}]}]})
    out({"tasks": [{"lastStatus": "STOPPED", "containers": [{"name": name, "exitCode": int(os.environ.get("STUB_TASK_EXIT") or 0)}]}]})
if cmd == "ecr get-login-password": print("''' + SECRET + r'''"); sys.exit(0)
if cmd == "ecr describe-images":
    tag = flag("--image-ids").split("=", 1)[1]
    if tag in world["images"].get(flag("--repository-name"), []): out({"imageDetails": [{"imageTags": [tag]}]})
    err("ImageNotFoundException")
if cmd == "ssm describe-parameters":
    path = flag("--parameter-filters").split("Values=", 1)[1]
    out({"Parameters": [{"Name": k} for k in world["parameters"] if k.startswith(path)]})
if cmd == "ssm get-parameter":
    if flag("--name") in world["parameters"]: out({"Parameter": {"Name": flag("--name"), "Value": world["parameters"][flag("--name")]}})
    err("ParameterNotFound")
if cmd == "lambda get-function-configuration":
    fn = world["functions"].get(flag("--function-name"))
    if fn is None: err("ResourceNotFoundException")
    out({"State": fn.get("State", "Active"), "LastUpdateStatus": fn.get("LastUpdateStatus", "Successful")})
if cmd == "lambda update-function-code":
    path = flag("--zip-file")
    assert path.startswith("fileb://"), path
    world["functions"][flag("--function-name")]["code"] = open(path[len("fileb://"):]).read(); save()
    out({"FunctionName": flag("--function-name")})
if cmd == "elbv2 describe-target-health":
    out({"TargetHealthDescriptions": [{"TargetHealth": {"State": s}} for s in world["targets"][flag("--target-group-arn")]]})
sys.stderr.write("the stand-in has no answer for: %s\n" % cmd); sys.exit(252)
'''

FAKE_DOCKER = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "docker.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
if args[:1] == ["info"]: sys.exit(1 if os.environ.get("STUB_DOCKER_DOWN") else 0)
if args[:2] == ["buildx", "version"]: sys.exit(0)
if args[:1] == ["login"]:
    open(os.path.join(d, "login.seen"), "w").write("yes" if sys.stdin.read().strip() else "empty")
    sys.exit(0)
if args[:2] == ["buildx", "build"]:
    image = args[args.index("-t") + 1]
    repo, tag = image.split("/", 1)[1].rsplit(":", 1)
    named = [a for a, prev in zip(args[1:], args) if prev == "--build-arg" and "=" not in a]
    with open(os.path.join(d, "builds.log"), "a") as f:
        f.write(json.dumps({"image": image, "built_from": open(os.path.join(args[-1], "VERSION.txt")).read().strip(),
                            "handed_over": {n: os.environ.get(n) for n in named}}) + "\n")
    if os.environ.get("STUB_BUILD_FAILS"): sys.exit(1)
    if not os.environ.get("STUB_BUILD_LIES"):   # exit 0 with nothing pushed
        W = os.path.join(d, "world.json"); world = json.load(open(W))
        world["images"].setdefault(repo, []).append(tag); json.dump(world, open(W, "w"))
    sys.exit(0)
sys.exit(252)
'''

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "gh.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
W = os.path.join(d, "world.json")
world = json.load(open(W))
def save(): json.dump(world, open(W, "w"))
def flag(n): return args[args.index(n) + 1] if n in args else None
if os.environ.get("STUB_GH_DOWN"): sys.stderr.write("error connecting to the code host\n"); sys.exit(1)
if args[:2] == ["auth", "status"]: sys.exit(0)
if args[:2] == ["run", "list"]:
    rows = [r for r in world["runs"] if not flag("--commit") or r["headSha"] == flag("--commit")]
    print(json.dumps(rows)); sys.exit(0)
if args[:2] == ["workflow", "run"]:
    head = subprocess.run(["git", "ls-remote", "origin", "refs/heads/" + flag("--ref")], capture_output=True, text=True).stdout.split()[0]
    fields = dict(a.split("=", 1) for a, prev in zip(args[1:], args) if prev == "-f")
    run = {"databaseId": 100 + len(world["runs"]), "status": "in_progress", "polls": 1, "headSha": os.environ.get("STUB_RUN_SHA") or head,
           "conclusion": os.environ.get("STUB_RUN_ENDS") or "success", "inputs": fields}
    run["url"] = "https://code.host.test/o/r/actions/runs/%d" % run["databaseId"]
    world["runs"].append(run)
    if run["conclusion"] == "success" and not os.environ.get("STUB_RUN_DOES_NOTHING"):
        # The run "releases": every service named moves to an image of the commit.
        for name in (os.environ.get("STUB_RUN_RELEASES") or "").split(","):
            svc = world["services"].get(name)
            if svc:
                arn = "arn:aws:ecs:test:acct:task-definition/%s:%d" % (name, len(world["taskdefs"]) + 1)
                world["taskdefs"][arn] = {"containerDefinitions": [{"name": svc["container"], "image": "reg/x:rel-" + fields["commit"]}]}
                svc["deployments"][0]["taskDefinition"] = arn
    save()
    if not os.environ.get("STUB_RUN_SAYS_NOTHING"): print(run["url"])
    sys.exit(0)
if args[:2] == ["run", "view"]:
    run = next(r for r in world["runs"] if str(r["databaseId"]) == args[2])
    if run["polls"] > 0: run["polls"] -= 1
    else: run["status"] = "completed"
    save(); print(json.dumps(run)); sys.exit(0)
sys.exit(252)
'''

API = {"name": "api", "kind": "service", "paths": ["api/**", "shared/**"], "service": "demo-api", "container": "api",
       "repository": "demo-api", "dockerfile": "api/Dockerfile", "task_definition": "deploy/api-task.json",
       "build_args": {"GIT_COMMIT": "{commit}"},
       "data_change": {"task_definition": "deploy/api-migrate-task.json", "container": "migrate",
                       "guard": "test ! -f api/db/migrations/DROP.sql"}}
WEB = {"name": "web", "kind": "service", "paths": ["web/**", "shared/**"], "service": "demo-web", "container": "web",
       "repository": "demo-web", "dockerfile": "web/Dockerfile", "task_definition": "deploy/web-task.json",
       "after": ["api"], "build_args_from_parameters": {"PUBLIC_ID": "/demo/production/PUBLIC_ID"},
       "optional_build_args_from_parameters": {"EXTRA_ID": "/demo/production/EXTRA_ID"}}
JOBS = {"name": "jobs", "kind": "functions", "paths": ["functions/**"], "after": ["api"],
        "functions": [{"name": "demo-nightly", "package": "sh scripts/package.sh nightly {out}"}]}
CONFIG = {"go_live_version": 1, "project": "demo", "release": {
    "region": "xx-test-1", "main_branch": "main", "branch": "production", "cluster": "demo",
    "image_tag_prefix": "rel-", "image_platform": "linux/arm64", "workflow": "release.yml",
    "minutes": {"rollout": 0.03, "data_change": 0.03, "function": 0.03, "run": 0.03},
    "settings": {"names_file": ".env.example", "parameter_path": "/demo/production/", "kept_elsewhere": ["PORT"]},
    "parts": [API, WEB, JOBS]}}

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
CHANGES = {"ecs register-task-definition", "ecs update-service", "ecs run-task", "lambda update-function-code"}


def git(cwd, *args):
    p = subprocess.run(["git"] + list(args), cwd=cwd, env=dict(os.environ, **GIT_ENV), capture_output=True, text=True)
    assert p.returncode == 0, "git %s: %s" % (" ".join(args), p.stderr)
    return p.stdout.strip()


def write(root, path, text):
    full = os.path.join(root, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as fh:
        fh.write(text)


class World:
    """A project with three parts, released at commit A, with B, C and D landed since."""

    def __init__(self, case, config=CONFIG):
        tmp = tempfile.TemporaryDirectory(prefix="go-live-test-")
        case.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.origin, self.repo, self.bin = (os.path.join(self.dir, n) for n in ("origin.git", "repo", "bin"))
        os.makedirs(self.bin)
        for name, text in (("aws", FAKE_AWS), ("docker", FAKE_DOCKER), ("gh", FAKE_GH)):
            path = os.path.join(self.bin, name)
            with open(path, "w") as fh:
                fh.write(text.replace("#!/usr/bin/env python3", "#!" + sys.executable, 1))
            os.chmod(path, 0o755)
        git(self.dir, "init", "-q", "--bare", self.origin)
        git(self.origin, "symbolic-ref", "HEAD", "refs/heads/main")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q")
        git(self.repo, "symbolic-ref", "HEAD", "refs/heads/main")
        git(self.repo, "remote", "add", "origin", self.origin)
        task = lambda family, name: json.dumps({"family": family, "executionRoleArn": "role-in-${AWS_ACCOUNT_ID}",  # noqa: E731
                                                "containerDefinitions": [{"name": name, "image": "PLACEHOLDER"}]})
        for path, text in ((".zuuba/go-live.json", json.dumps(config, indent=2)), (".env.example", "API_KEY=\nPORT=3000\n"),
                           ("api/Dockerfile", "FROM scratch\n"), ("api/app.txt", "api 1\n"),
                           ("api/db/migrations/001.sql", "create\n"), ("web/Dockerfile", "FROM scratch\n"),
                           ("web/app.txt", "web 1\n"), ("functions/nightly/handler.txt", "nightly 1\n"),
                           ("deploy/api-task.json", task("demo-api", "api")), ("deploy/web-task.json", task("demo-web", "web")),
                           ("deploy/api-migrate-task.json", task("demo-api-migrate", "migrate")),
                           ("scripts/package.sh", 'cat "functions/$1/handler.txt" > "$2"\n'),
                           (".github/workflows/release.yml", "name: release\n")):
            write(self.repo, path, text)
        self.A = self.commit("A")
        git(self.repo, "push", "-q", "origin", "main", "%s:refs/heads/production" % self.A)
        self.B = self.commit("B", ("api/app.txt", "api 2\n"), ("api/db/migrations/002.sql", "add column\n"))
        self.C = self.commit("C", ("web/app.txt", "web 2\n"))
        self.D = self.commit("D", ("functions/nightly/handler.txt", "nightly 2\n"))
        git(self.repo, "push", "-q", "origin", "main")
        self.account = "1234" * 3
        registry = "%s.dkr.ecr.xx-test-1.amazonaws.com" % self.account
        self.world = {"account": self.account, "tasks": {}, "runs": [],
                      "taskdefs": {}, "services": {}, "images": {"demo-api": ["rel-" + self.A], "demo-web": ["rel-" + self.A]},
                      "parameters": {"/demo/production/API_KEY": SETTING, "/demo/production/PUBLIC_ID": SETTING},
                      "functions": {"demo-nightly": {"code": "nightly 1\n"}}, "targets": {"tg-api": ["healthy", "healthy"]}}
        for name, container in (("demo-api", "api"), ("demo-web", "web")):
            arn = "arn:aws:ecs:test:acct:task-definition/%s:1" % name
            self.world["taskdefs"][arn] = {"containerDefinitions": [{"name": container, "image": "%s/%s:rel-%s" % (registry, name, self.A)}]}
            self.world["services"][name] = {
                "container": container, "desiredCount": 2, "runningCount": 2,
                "deployments": [{"status": "PRIMARY", "rolloutState": "COMPLETED", "taskDefinition": arn}],
                "networkConfiguration": {"awsvpcConfiguration": {"subnets": ["subnet-1"], "securityGroups": ["sg-1"], "assignPublicIp": "DISABLED"}},
                "loadBalancers": [{"targetGroupArn": "tg-api"}] if container == "api" else []}
        self.save()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "GH_", "GITHUB_", "STUB_", "ZUUBA_"))}
        self.env.update(GIT_ENV, PATH="%s:/usr/bin:/bin" % self.bin, STUB_DIR=self.dir, HOME=os.path.join(self.dir, "home"),
                        ZUUBA_GOLIVE_STATE=os.path.join(self.dir, "state"), ZUUBA_GOLIVE_POLL_SECONDS="0.01")

    def commit(self, label, *files):
        for path, text in files:
            write(self.repo, path, text)
        write(self.repo, "VERSION.txt", label + "\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", label)
        return git(self.repo, "rev-parse", "HEAD")

    def save(self):
        with open(os.path.join(self.dir, "world.json"), "w") as fh:
            json.dump(self.world, fh)

    def load(self):
        with open(os.path.join(self.dir, "world.json")) as fh:
            self.world = json.load(fh)
        return self.world

    def run(self, *args, **extra):
        p = subprocess.run([sys.executable, TOOL] + list(args), cwd=self.repo, env=dict(self.env, **extra), capture_output=True, text=True)
        p.last = (p.stdout.strip().splitlines() or [""])[-1]
        return p

    def log(self, name):
        try:
            with open(os.path.join(self.dir, name)) as fh:
                return [json.loads(line) for line in fh if line.strip()]
        except OSError:
            return []

    def cloud_calls(self):
        return [" ".join(c[:2]) for c in self.log("aws.log")]

    def changes(self):
        """Every call that changes something outside this machine."""
        return ([c for c in self.cloud_calls() if c in CHANGES]
                + ["docker " + " ".join(c[:2]) for c in self.log("docker.log") if c[:1] == ["login"] or c[:2] == ["buildx", "build"]]
                + ["gh " + " ".join(c[:2]) for c in self.log("gh.log") if c[:2] == ["workflow", "run"]])

    def branch(self, name="production"):
        return git(self.origin, "rev-parse", "refs/heads/" + name)

    def serves(self, service):
        w = self.load()
        return w["taskdefs"][w["services"][service]["deployments"][0]["taskDefinition"]]["containerDefinitions"][0]["image"].rsplit("rel-", 1)[1]


class Running(unittest.TestCase):
    def test_it_prints_the_release_branch_when_every_part_serves_it(self):
        w = World(self)
        p = w.run("running")
        self.assertEqual((p.returncode, p.stdout.strip()), (0, w.A), p.stderr)

    def test_a_branch_that_moved_without_a_release_does_not_fool_it(self):
        w = World(self)
        git(w.repo, "push", "-q", "origin", "%s:refs/heads/production" % w.C)
        p = w.run("running")
        # api and web changed since A and still run A: production runs A, whatever the branch says.
        self.assertEqual((p.returncode, p.stdout.strip()), (0, w.A), p.stderr)
        self.assertIn("BEHIND", p.stderr)

    def test_a_part_the_release_did_not_touch_may_stay_on_its_older_image(self):
        w = World(self)
        git(w.repo, "push", "-q", "origin", "%s:refs/heads/production" % w.B)
        w.world["taskdefs"]["arn:aws:ecs:test:acct:task-definition/demo-api:1"]["containerDefinitions"][0]["image"] = "r/demo-api:rel-" + w.B
        w.save()
        p = w.run("running")   # web still runs A, and nothing of web changed between A and B
        self.assertEqual((p.returncode, p.stdout.strip()), (0, w.B), p.stderr)

    def test_it_fails_and_prints_no_commit_when_a_service_is_mid_release(self):
        w = World(self)
        w.world["services"]["demo-web"]["deployments"].append({"status": "ACTIVE", "rolloutState": "COMPLETED", "taskDefinition": "x"})
        w.save()
        p = w.run("running")
        self.assertEqual((p.returncode, p.stdout), (1, ""), p.stderr)
        self.assertIn("not settled", p.stderr)

    def test_it_fails_when_an_image_names_no_commit_or_the_cloud_cannot_be_asked(self):
        w = World(self)
        w.world["taskdefs"]["arn:aws:ecs:test:acct:task-definition/demo-web:1"]["containerDefinitions"][0]["image"] = "r/demo-web:latest"
        w.save()
        p = w.run("running")
        self.assertEqual((p.returncode, p.stdout), (1, ""), p.stderr)
        p = World(self).run("running", STUB_AWS_DOWN="1")
        self.assertEqual((p.returncode, p.stdout), (1, ""), p.stderr)


class Start(unittest.TestCase):
    def test_a_dry_run_says_what_it_would_do_and_changes_nothing(self):
        w = World(self)
        p = w.run("start", "--commit", w.D, "--base", w.A, "--dry-run")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(p.last.startswith("DRY RUN, nothing changed"), p.last)
        for step in ("move the release branch", "build and push the api image", "run the stored-data step of api",
                     "point service demo-api", "build and push the web image", "update the code of function demo-nightly"):
            self.assertIn("would: " + step, p.stderr)
        self.assertEqual(w.changes(), [])
        self.assertEqual(w.branch(), w.A)
        self.assertEqual(w.serves("demo-api"), w.A)

    def test_it_releases_in_order_and_ends_only_when_production_runs_the_commit(self):
        w = World(self)
        p = w.run("start", "--commit", w.D, "--base", w.A)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.last, "LANDED %s: api, web, jobs; stored data: applied by api" % w.D)
        self.assertEqual(w.branch(), w.D)
        self.assertEqual((w.serves("demo-api"), w.serves("demo-web")), (w.D, w.D))
        self.assertEqual(w.load()["functions"]["demo-nightly"]["code"], "nightly 2\n")
        calls = w.log("aws.log")
        at = lambda *words: next(i for i, c in enumerate(calls) if all(x in c for x in words))  # noqa: E731
        # The change to stored data is applied before the new api serves, and web goes after api.
        self.assertLess(at("run-task"), at("update-service", "demo-api"))
        self.assertLess(at("update-service", "demo-api"), at("update-service", "demo-web"))
        self.assertLess(at("update-service", "demo-api"), at("update-function-code"))
        # The stored-data step ran from the new image, on the live service's own network settings.
        task = list(w.world["tasks"].values())[0]
        self.assertEqual(w.world["taskdefs"][task["td"]]["containerDefinitions"][0]["image"].rsplit("rel-", 1)[1], w.D)
        self.assertEqual(task["net"]["awsvpcConfiguration"]["assignPublicIp"], "DISABLED")
        self.assertEqual(w.run("running").stdout.strip(), w.D)

    def test_it_releases_exactly_the_commit_it_was_given_not_the_tip(self):
        w = World(self)   # the main branch is at D; C is what was checked
        write(w.repo, "web/app.txt", "edited in the working tree, never committed\n")
        p = w.run("start", "--commit", w.C, "--base", w.A)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual({b["built_from"] for b in w.log("builds.log")}, {"C"})
        self.assertEqual(w.branch(), w.C)
        self.assertEqual(w.load()["functions"]["demo-nightly"]["code"], "nightly 1\n")   # D's change waits
        self.assertIn("api, web", p.last)

    def test_only_the_parts_whose_paths_changed_are_built(self):
        w = World(self)
        p = w.run("start", "--commit", w.B, "--base", w.A)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual([b["image"].split("/")[1].split(":")[0] for b in w.log("builds.log")], ["demo-api"])
        self.assertEqual((w.serves("demo-api"), w.serves("demo-web")), (w.B, w.A))

    def test_no_secret_is_an_argument_or_a_line_of_output(self):
        w = World(self)
        p = w.run("start", "--commit", w.D, "--base", w.A)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        seen = p.stdout + p.stderr + json.dumps(w.log("aws.log")) + json.dumps(w.log("docker.log")) + json.dumps(w.log("gh.log"))
        self.assertNotIn(SECRET, seen)
        self.assertNotIn(SETTING, seen)
        with open(os.path.join(w.dir, "login.seen")) as fh:
            self.assertEqual(fh.read(), "yes")   # the registry got its password, through a pipe
        web = [b for b in w.log("builds.log") if "demo-web" in b["image"]][0]
        # The setting reached the build by name, through the environment; the optional one was empty.
        self.assertEqual(web["handed_over"], {"PUBLIC_ID": SETTING, "EXTRA_ID": ""})
        state = os.path.join(w.dir, "state")
        for name in os.listdir(state):
            with open(os.path.join(state, name)) as fh:
                self.assertNotIn(SETTING, fh.read())

    def refused(self, w, p, words):
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertTrue(p.last.startswith("REFUSED, nothing changed:"), p.last)
        self.assertIn(words, p.last)
        self.assertEqual(w.changes(), [])
        self.assertEqual(w.branch(), w.A)

    def test_it_refuses_while_another_release_is_under_way(self):
        w = World(self)
        w.world["runs"].append({"databaseId": 7, "status": "in_progress", "headSha": w.B, "url": "run-7"})
        w.save()
        self.refused(w, w.run("start", "--commit", w.D, "--base", w.A), "another release is under way")
        w = World(self)
        self.refused(w, w.run("start", "--commit", w.D, "--base", w.A, STUB_GH_DOWN="1"), "could not ask the code host")
        w = World(self)
        w.world["services"]["demo-api"]["deployments"].append({"status": "ACTIVE", "rolloutState": "COMPLETED", "taskDefinition": "x"})
        w.save()
        self.refused(w, w.run("start", "--commit", w.D, "--base", w.A), "not settled")

    def test_two_starts_on_one_machine_cannot_run_together(self):
        w = World(self)
        first = subprocess.Popen([sys.executable, TOOL, "start", "--commit", w.D, "--base", w.A], cwd=w.repo,
                                 env=dict(w.env, STUB_STUCK="demo-api", ZUUBA_GOLIVE_POLL_SECONDS="0.2"),
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(first.kill)
        lock = os.path.join(w.dir, "state", "release.lock")
        for _ in range(100):
            if os.path.exists(lock):
                break
            time.sleep(0.05)
        p = w.run("start", "--commit", w.D, "--base", w.A)
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("another run of this tool", p.last)
        first.communicate(timeout=30)

    def test_it_refuses_when_a_setting_production_needs_is_missing(self):
        w = World(self)
        del w.world["parameters"]["/demo/production/API_KEY"]
        w.save()
        self.refused(w, w.run("start", "--commit", w.D, "--base", w.A), "API_KEY")
        # The names are read from the commit being released, not from the working tree.
        w = World(self)
        write(w.repo, ".env.example", "API_KEY=\nNEW_KEY_ONLY_IN_THE_TREE=\n")
        self.assertEqual(w.run("start", "--commit", w.D, "--base", w.A, "--dry-run").returncode, 0)
        w = World(self)
        del w.world["parameters"]["/demo/production/PUBLIC_ID"]
        w.save()
        self.refused(w, w.run("start", "--commit", w.D, "--base", w.A), "/demo/production/PUBLIC_ID")

    def test_it_refuses_when_history_does_not_line_up(self):
        w = World(self)
        git(w.repo, "checkout", "-q", "-b", "side", w.A)
        side = w.commit("S")
        git(w.repo, "push", "-q", "origin", "side", "+%s:refs/heads/production" % side)
        git(w.repo, "checkout", "-q", "main")
        p = w.run("start", "--commit", w.D)
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("history does not line up", p.last)
        self.assertEqual((w.changes(), w.branch()), ([], side))
        w = World(self)
        self.refused(w, w.run("start", "--commit", side, "--base", w.A), "is not a commit this checkout has")

    def test_it_refuses_a_commit_that_has_not_landed_a_name_and_a_stale_base(self):
        w = World(self)
        git(w.repo, "checkout", "-q", "-b", "side", w.A)
        side = w.commit("S")
        git(w.repo, "checkout", "-q", "main")
        self.refused(w, w.run("start", "--commit", side, "--base", w.A), "only a commit that has landed")
        self.refused(w, w.run("start", "--commit", "main", "--base", w.A), "takes a commit id")
        self.refused(w, w.run("start", "--commit", w.D, "--base", w.B), "someone else released in between")

    def test_it_refuses_what_it_can_see_will_fail_before_changing_anything(self):
        w = World(self)
        self.refused(w, w.run("start", "--commit", w.D, "--base", w.A, STUB_DOCKER_DOWN="1"), "builder is not running")
        w = World(self)
        del w.world["functions"]["demo-nightly"]
        w.save()
        self.refused(w, w.run("start", "--commit", w.D, "--base", w.A), "could not read function demo-nightly")
        w = World(self)
        bad = w.commit("E", ("api/db/migrations/DROP.sql", "drop\n"))
        git(w.repo, "push", "-q", "origin", "main")
        self.refused(w, w.run("start", "--commit", bad, "--base", w.A), "check on changes to stored data said no")
        w = World(self)
        bad = w.commit("E", ("deploy/web-task.json", json.dumps({"containerDefinitions": [{"name": "web"}, {"name": "side", "image": "PLACEHOLDER"}]})),
                       ("web/app.txt", "web 3\n"))
        git(w.repo, "push", "-q", "origin", "main")
        self.refused(w, w.run("start", "--commit", bad, "--base", w.A), "no image for side")

    def failed(self, p, words):
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertTrue(p.last.startswith("FAILED:"), p.last)
        self.assertIn(words, p.last)

    def test_a_failed_change_to_stored_data_stops_the_new_code_going_out(self):
        for extra in ({"STUB_TASK_EXIT": "1"}, {"STUB_TASK_NOEXIT": "1"}, {"STUB_TASK_NOSTART": "1"}):
            w = World(self)
            p = w.run("start", "--commit", w.D, "--base", w.A, **extra)
            self.failed(p, "stored-data step")
            self.assertIn("Not started: web, jobs", p.last)
            self.assertNotIn("ecs update-service", w.cloud_calls())
            self.assertEqual(w.serves("demo-api"), w.A)

    def test_a_service_that_went_back_to_its_old_version_is_never_called_landed(self):
        w = World(self)
        p = w.run("start", "--commit", w.D, "--base", w.A, STUB_ROLLBACK="demo-api")
        self.failed(p, "went back to its old version")
        self.assertEqual(w.serves("demo-api"), w.A)
        self.assertNotIn("demo-web", json.dumps([c for c in w.log("aws.log") if "update-service" in c]))
        self.assertEqual(w.run("running").stdout.strip(), w.A)   # the branch moved; production did not

    def test_a_rollout_that_never_settles_fails_instead_of_waiting_for_ever(self):
        w = World(self)
        self.failed(w.run("start", "--commit", w.D, "--base", w.A, STUB_STUCK="demo-api"), "had not settled")

    def test_a_build_that_exits_zero_without_pushing_is_caught_at_the_registry(self):
        w = World(self)
        self.failed(w.run("start", "--commit", w.D, "--base", w.A, STUB_BUILD_LIES="1"), "the registry does not hold")
        self.assertNotIn("ecs run-task", w.cloud_calls())
        w = World(self)
        self.failed(w.run("start", "--commit", w.D, "--base", w.A, STUB_BUILD_FAILS="1"), "build and push the api image")

    def test_the_run_writes_down_how_it_ended(self):
        w = World(self)
        self.assertEqual(w.run("status").stdout.strip(), "state=none")
        w.run("start", "--commit", w.D, "--base", w.A)
        with open(os.path.join(w.dir, "state", "release.state")) as fh:
            text = fh.read()
        self.assertEqual(text.count("state="), 1)
        self.assertIn("state=exited\n", text)
        self.assertIn("code=0\n", text)
        w = World(self)
        w.run("start", "--commit", w.D, "--base", w.A, STUB_TASK_EXIT="1")
        self.assertIn("state=exited what=start %s code=1" % w.D, w.run("status").stdout)

    def test_a_killed_run_says_killed_and_a_dead_one_is_not_taken_for_running(self):
        w = World(self)
        run = subprocess.Popen([sys.executable, TOOL, "start", "--commit", w.D, "--base", w.A], cwd=w.repo,
                               env=dict(w.env, STUB_STUCK="demo-api", ZUUBA_GOLIVE_POLL_SECONDS="0.2",
                                        ZUUBA_GOLIVE_STATE=os.path.join(w.dir, "state")),
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(run.kill)
        for _ in range(200):
            if "ecs update-service" in w.cloud_calls():
                break
            time.sleep(0.05)
        self.assertIn("state=running", w.run("status").stdout)
        run.send_signal(signal.SIGTERM)
        run.communicate(timeout=20)
        self.assertIn("state=killed", w.run("status").stdout)
        self.assertIn("signal=SIGTERM", w.run("status").stdout)
        # A process killed too hard to write anything leaves `running` behind: the reader checks the process.
        path = os.path.join(w.dir, "state", "release.state")
        with open(path, "w") as fh:
            fh.write("state=running\npid=%d\nwhat=start x\n" % run.pid)
        self.assertIn("state=died", w.run("status").stdout)


class ThroughTheCodeHost(unittest.TestCase):
    def start(self, w, **extra):
        return w.run("start", "--commit", w.C, "--base", w.A, "--via", "code-host", **extra)

    def test_it_asks_for_one_run_on_the_release_branch_and_waits_for_it(self):
        w = World(self)
        p = self.start(w, STUB_RUN_RELEASES="demo-api,demo-web")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(p.last.startswith("LANDED " + w.C), p.last)
        asked = [c for c in w.log("gh.log") if c[:2] == ["workflow", "run"]]
        self.assertEqual(asked, [["workflow", "run", "release.yml", "--ref", "production", "-f", "commit=" + w.C, "-f", "base=" + w.A]])
        self.assertEqual(w.branch(), w.C)
        self.assertEqual([c for c in w.changes() if not c.startswith("gh ")], [])   # this machine built nothing

    def test_a_run_whose_id_was_not_given_back_is_still_found(self):
        w = World(self)
        p = self.start(w, STUB_RUN_RELEASES="demo-api,demo-web", STUB_RUN_SAYS_NOTHING="1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_a_green_run_is_not_enough_production_must_run_the_commit(self):
        w = World(self)
        p = self.start(w, STUB_RUN_DOES_NOTHING="1")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("production runs %s, not %s" % (w.A[:12], w.C[:12]), p.last)

    def test_a_failed_run_or_a_run_of_another_commit_is_a_failure(self):
        w = World(self)
        p = self.start(w, STUB_RUN_ENDS="failure")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("run ended failure", p.last)
        w = World(self)
        p = self.start(w, STUB_RUN_RELEASES="demo-api,demo-web", STUB_RUN_SHA=w.B)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("the code host ran commit", p.last)

    def test_a_dry_run_asks_for_nothing(self):
        w = World(self)
        p = self.start_dry(w)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("would: ask the code host to run release.yml", p.stderr)
        self.assertEqual((w.changes(), w.branch()), ([], w.A))

    def start_dry(self, w):
        return w.run("start", "--commit", w.C, "--base", w.A, "--via", "code-host", "--dry-run")

    def test_on_the_runner_the_same_file_does_the_work(self):
        w = World(self)
        git(w.repo, "push", "-q", "origin", "%s:refs/heads/production" % w.C)   # the machine that asked moved the branch
        w.world["runs"].append({"databaseId": 100, "status": "in_progress", "headSha": w.C, "url": "run-100"})
        w.save()
        p = w.run("start", "--commit", w.C, "--base", w.A, "--on-runner")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(w.log("gh.log"), [])   # the runner needs no access to the code host's runs
        self.assertEqual((w.serves("demo-api"), w.serves("demo-web")), (w.C, w.C))
        w = World(self)   # the branch is not where the run was asked for: refuse
        p = w.run("start", "--commit", w.C, "--base", w.A, "--on-runner")
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)


class Undo(unittest.TestCase):
    def released(self, commit="D"):
        w = World(self)
        p = w.run("start", "--commit", getattr(w, commit), "--base", w.A)
        assert p.returncode == 0, p.stdout + p.stderr
        for name in ("aws.log", "docker.log", "builds.log"):
            os.remove(os.path.join(w.dir, name))
        return w

    def test_it_puts_the_old_code_back_and_runs_no_step_for_stored_data(self):
        w = self.released()
        p = w.run("undo", "--commit", w.A)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(p.last.startswith("UNDONE: production runs %s again" % w.A), p.last)
        self.assertIn("stored data: not touched, and not undone", p.last)
        self.assertEqual((w.serves("demo-api"), w.serves("demo-web")), (w.A, w.A))
        self.assertEqual(w.load()["functions"]["demo-nightly"]["code"], "nightly 1\n")
        self.assertNotIn("ecs run-task", w.cloud_calls())
        self.assertEqual(w.log("builds.log"), [])        # the registry still held A's images
        self.assertEqual(w.branch(), w.D)                # the release branch is never moved back
        self.assertEqual(w.run("running").stdout.strip(), w.A)
        # Dependents go back first: web before the api it calls.
        calls = [c for c in w.log("aws.log") if "update-service" in c]
        self.assertEqual([c[c.index("--service") + 1] for c in calls], ["demo-web", "demo-api"])

    def test_an_image_the_registry_no_longer_holds_is_built_again_from_the_old_commit(self):
        w = self.released()
        w.load()["images"]["demo-web"] = []
        w.save()
        p = w.run("undo", "--commit", w.A)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual([(b["image"].split("/")[1].split(":")[0], b["built_from"]) for b in w.log("builds.log")], [("demo-web", "A")])

    def test_a_dry_run_changes_nothing_and_it_only_goes_back(self):
        w = self.released("B")
        p = w.run("undo", "--commit", w.A, "--dry-run")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("would: point service demo-api", p.stderr)
        self.assertEqual((w.changes(), w.serves("demo-api")), ([], w.B))
        p = w.run("undo", "--commit", w.D)
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("undo only goes back", p.last)
        self.assertEqual(w.run("undo", "--commit", w.B).returncode, 3)


class Health(unittest.TestCase):
    def test_healthy_is_exit_zero_and_anything_else_is_not(self):
        w = World(self)
        p = w.run("health")
        self.assertEqual((p.returncode, p.last), (0, "HEALTHY"), p.stderr)
        w.world["targets"]["tg-api"] = ["healthy", "unhealthy"]
        w.save()
        p = w.run("health")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("api: the load balancer sees", p.last)
        w = World(self)
        w.world["services"]["demo-web"]["runningCount"] = 1
        w.world["functions"]["demo-nightly"]["LastUpdateStatus"] = "Failed"
        w.save()
        p = w.run("health")
        self.assertEqual(p.returncode, 1)
        self.assertIn("web: 1 of 2 copies running", p.last)
        self.assertIn("demo-nightly: state Active, last update Failed", p.last)
        p = World(self).run("health", STUB_AWS_DOWN="1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("could not tell", p.last)


class Configuration(unittest.TestCase):
    def test_a_setting_the_pack_does_not_know_is_an_error(self):
        w = World(self, dict(CONFIG, release=dict(CONFIG["release"], regoin="typo")))
        p = w.run("running")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("release.regoin is not a setting this pack knows", p.stdout + p.stderr)

    def test_check_compares_the_file_with_the_profile_and_changes_nothing(self):
        w = World(self)
        write(w.repo, ".zuuba/profile.json", json.dumps({
            "project": {"slug": "demo"}, "cloud": {"region": "somewhere-else"}, "code_home": {"main_branch": "main"},
            "release": {"stored_data_paths": ["api/db/migrations/**", "jobs/schema/**"]}}))
        p = w.run("check")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("release.region is xx-test-1 here and somewhere-else in the profile", p.stderr)
        self.assertIn("jobs/schema/** changes stored data, but no part with a data_change", p.stderr)
        self.assertNotIn("api/db/migrations/** changes", p.stderr)
        self.assertEqual(w.log("aws.log"), [])

    def test_the_example_configuration_is_one_the_tools_accept(self):
        sys.path.insert(0, HERE)
        import golive
        import release
        with open(os.path.join(HERE, "go-live.example.json")) as fh:
            cfg = golive.load_config(None, text=fh.read())
        rel = release.release_config(cfg)
        self.assertEqual([p["name"] for p in release.ordered(rel["parts"])][0], "api")

    def test_no_real_client_can_be_reached_from_these_tests(self):
        w = World(self)
        for tool in ("aws", "docker", "gh"):
            found = subprocess.run(["/bin/sh", "-c", "command -v " + tool], env=w.env, capture_output=True, text=True).stdout.strip()
            self.assertEqual(found, os.path.join(w.bin, tool))


if __name__ == "__main__":
    unittest.main()
