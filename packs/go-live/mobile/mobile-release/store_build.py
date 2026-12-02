#!/usr/bin/env python3
"""store_build: build one platform's app, start it once, and send it for review.

  run --platform ios|android --commit C --version V --tree T --notes-file F
      [--review-notes-file F] (--server-runs R | --no-server)
      [--resume] [--skip-launch-check] [--dry-run]
      The stages, in order: build, launch, upload, review, verify. Each stage
      that finishes is written down. Last line of stdout, and exit status:
        SENT <platform> <version> (<build>): the store says ...     0
        REFUSED, nothing changed: <why>                             3
        STOPPED at <stage>: <why>                                   1
  status --platform P
      What the last run on this machine did: running, exited, killed or died,
      and the stages it finished.
  built-from --version V [--platform P]
      The commit Expo says the store build of version V was made from.

Five rules, each learned at a cost (the playbook says why):
  * "Sent" comes only from the store's own answer, in the verify stage.
  * The run writes down that it ended, and how. A log that stops is not that.
  * The exact build to be sent is started once before it is sent.
  * A run that stopped is resumed from the stage it reached. A build is never
    made twice: before building, Expo is asked whether it already has one.
  * Nothing is asked while it runs. What the user must decide comes in as
    arguments, before it starts.
"""

import argparse
import json
import os
import plistlib
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import launch_check  # noqa: E402
import mobile as m  # noqa: E402
import stores  # noqa: E402
from mobile import Failure, Refusal, g, say  # noqa: E402

STAGES = ("build", "launch", "upload", "review", "verify")
LIVE = ("new", "in-queue", "in-progress")


def status_of(build):
    return str(build.get("status", "")).lower().replace("_", "-")


def download(url, dest):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        with urllib.request.urlopen(url, timeout=300) as resp, open(dest + ".part", "wb") as fh:
            shutil.copyfileobj(resp, fh)
    except (urllib.error.URLError, OSError) as err:
        raise Failure("the build could not be fetched from Expo (%s)" % type(err).__name__)
    os.replace(dest + ".part", dest)
    return dest


class Run:
    def __init__(self, args, repo, cfg, out):
        self.args, self.repo, self.cfg, self.out = args, repo, cfg, out
        self.mob = m.mobile_config(cfg)
        self.platform = args.platform
        self.conf = m.platform_config(self.mob, self.platform)
        self.commit = g.commit_of(repo, args.commit, "--commit")
        self.tree = os.path.abspath(args.tree)
        self.expo = m.Expo(out, os.path.join(self.tree, self.mob["app_dir"]))
        self.state = g.state_dir(cfg)
        self.path = os.path.join(self.state, "mobile-%s.json" % self.platform)
        self.on_machine = self.platform == "ios" and self.conf.get("build_on") == "machine"
        self.record = {"commit": self.commit, "version": args.version, "platform": self.platform, "done": [], "build": {}}

    # -- the record --

    def save(self):
        os.makedirs(self.state, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(self.record, fh, indent=2, sort_keys=True)
        os.replace(tmp, self.path)

    def take_up(self):
        """Start fresh, or carry on from the stage an earlier run reached."""
        try:
            with open(self.path) as fh:
                old = json.load(fh)
        except (OSError, ValueError):
            old = None
        same = bool(old) and (old.get("commit"), old.get("version")) == (self.commit, self.args.version)
        if self.args.resume:
            if not same:
                raise Refusal("there is no earlier run of this commit and version on this machine to resume")
            self.record = old
        elif same and "verify" not in old.get("done", []):
            raise Refusal("an earlier run of this commit stopped after %s. Carry on with --resume: nothing already done "
                          "is done again, and the build is not made again" % (old["done"][-1] if old.get("done") else "starting"))

    # -- before anything changes --

    def look_before(self):
        m.tree_at(self.tree, self.commit)
        say(m.server_landed(self.repo, self.commit, self.args))
        self.expo.signed_in()
        self.notes = read_text(self.args.notes_file)
        self.review_notes = read_text(self.args.review_notes_file) if self.args.review_notes_file else ""
        stores.notes_fit(self.platform, self.notes, self.review_notes)
        if self.platform == "ios":
            self.store = stores.AppStore(self.conf, self.out.dry)
            if "review" not in self.record["done"]:
                free = self.store.next_version(self.args.version)
                if free != self.args.version:
                    raise Refusal("version %s is spent at the App Store; the next free one is %s. The app's version is "
                                  "changed through a change of its own, and then this starts again" % (self.args.version, free))
        else:
            self.store = stores.Play(self.conf, self.out.dry)
            self.store.token()
        if self.platform == "ios" and not self.args.skip_launch_check and not self.mob["profiles"].get("simulator"):
            raise Refusal("mobile.profiles.simulator is not set: without a simulator build the app cannot be started before it is sent")

    # -- Expo's builds --

    def expo_build(self, profile, what):
        """A finished build of this commit under one profile. Expo is asked
        first whether it has one, finished or on its way: a build is not made
        twice, whatever happened to the run that asked for it."""
        def known():
            rows = self.expo.ask("build:list", "--platform", self.platform, "--build-profile", profile, "--git-commit-hash", self.commit,
                                 "--limit", "10", "--json", "--non-interactive", why="could not ask Expo for its builds of this commit")
            rows = [r for r in (rows if isinstance(rows, list) else []) if status_of(r) in LIVE + ("finished",)]
            return next((r for r in rows if status_of(r) == "finished"), rows[0] if rows else None)

        build = known()
        if build:
            say("Expo already has a %s of this commit (%s, %s): using it" % (what, build.get("id"), status_of(build)))
        else:
            made = self.expo.do("ask Expo to make the %s for commit %s" % (what, self.commit[:12]), "build", "-p", self.platform, "-e", profile,
                                "--no-wait", "--json", "--non-interactive", "--message", "commit %s" % self.commit[:12], parse=False)
            if made is None:
                return None
            try:
                build = m.first(json.loads(made.stdout))
            except ValueError:
                build = {}
            if not build.get("id"):
                # The client's answer is not a documented layout. Ask Expo which build it now has for the commit.
                build = known()
            if not build or not build.get("id"):
                raise Failure("Expo took the request but names no build of this commit: look at its list before asking again")
        limit = time.time() + float(os.environ.get("ZUUBA_GOLIVE_TEST_MINUTES") or 120) * 60
        while status_of(build) != "finished":
            if status_of(build) not in LIVE:
                raise Failure("Expo's build %s ended %s" % (build.get("id"), status_of(build) or "in a state it did not name"))
            if time.time() > limit:
                raise Failure("Expo's build %s had not finished after two hours. It was left running" % build.get("id"))
            time.sleep(g.poll_seconds(30))
            build = self.expo.ask("build:view", build["id"], "--json", why="could not ask Expo about build %s" % build.get("id"))
        return build

    def artifact_of(self, build, name):
        url = (build.get("artifacts") or {}).get("applicationArchiveUrl") or (build.get("artifacts") or {}).get("buildUrl")
        if not url:
            raise Failure("Expo's build %s names no file to fetch" % build.get("id"))
        return download(url, os.path.join(self.state, "builds", name))

    def local_build(self, profile, dest, what):
        if os.path.isfile(dest):
            say("the %s is already on this machine (%s): using it" % (what, os.path.basename(dest)))
            return dest
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        try:
            # The client's own tidying-up has been seen to fail after the file was written.
            self.expo.do("make the %s on this machine for commit %s" % (what, self.commit[:12]), "build", "-p", "ios", "-e", profile,
                         "--local", "--non-interactive", "--output", dest, parse=False,
                         env=dict(self.out.env, EAS_LOCAL_BUILD_SKIP_CLEANUP="1"))
        except Failure as why:
            if not os.path.isfile(dest):
                raise
            say("note: %s, but the file was written: carrying on" % why)
        if not self.out.dry and not os.path.isfile(dest):
            raise Failure("the build ended without an error but wrote no file")
        return dest

    # -- the stages --

    def build(self):
        b = self.record["build"]
        if self.on_machine:
            dest = os.path.join(self.state, "builds", "%s-ios.ipa" % self.commit[:12])
            self.local_build(self.mob["profiles"]["store"], dest, "store build")
            if self.out.dry:
                return
            with zipfile.ZipFile(dest) as z:
                inner = next((n for n in z.namelist() if n.count("/") == 2 and n.endswith(".app/Info.plist")), None)
                info = plistlib.loads(z.read(inner)) if inner else {}
            version, number = info.get("CFBundleShortVersionString"), info.get("CFBundleVersion")
            b.update(where="machine", artifact=dest)
        else:
            build = self.expo_build(self.mob["profiles"]["store"], "store build")
            if build is None:
                return
            b.update(where="expo", id=build["id"])
            self.save()   # the build exists from here on, whatever happens next
            version, number = build.get("appVersion"), build.get("appBuildVersion")
            if build.get("gitCommitHash") and build["gitCommitHash"] != self.commit:
                raise Failure("Expo says build %s was made from %s, not from this commit" % (build["id"], build["gitCommitHash"][:12]))
            if not build.get("gitCommitHash"):
                say("note: Expo did not say which commit build %s was made from" % build["id"])
            if self.platform == "android" and not self.args.skip_launch_check:
                b["artifact"] = self.artifact_of(build, "%s.aab" % build["id"])
        if str(version) != self.args.version or not number:
            raise Failure("the build is version %s (build %s), not the version %s this release is for"
                          % (version, number or "none", self.args.version))
        b["number"] = str(number)

    def launch(self):
        if self.args.skip_launch_check:
            say("the build is NOT started before it is sent, on the user's word")
            self.record["launch"] = "not started before sending, on the user's word"
            return
        if self.out.dry:
            say("would: start the build once on %s, and stop here if it does not stay up"
                % ("an emulator" if self.platform == "android" else "a simulator, from a simulator build of the same commit"))
            return
        if self.platform == "android":
            target, expect = self.record["build"]["artifact"], self.record["build"]["number"]
        else:
            sim = self.mob["profiles"]["simulator"]
            packed = os.path.join(self.state, "builds", "%s-simulator.tar.gz" % self.commit[:12])
            if self.on_machine:
                self.local_build(sim, packed, "simulator build")
            elif not os.path.isfile(packed):
                self.artifact_of(self.expo_build(sim, "simulator build"), os.path.basename(packed))
            folder = os.path.join(self.state, "builds", "%s-simulator" % self.commit[:12])
            shutil.rmtree(folder, ignore_errors=True)
            with tarfile.open(packed) as tar:
                tar.extractall(folder, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
            target = next((os.path.join(root, d) for root, dirs, _ in os.walk(folder) for d in dirs if d.endswith(".app")), None)
            if not target:
                raise Failure("the simulator build holds no app")
            expect = None
        code, line = launch_check.check(self.platform, target, self.mob, expect)
        say(line)
        if code == g.REFUSED:
            raise Failure("the build does not stay up when it is started: do NOT send it. %s" % line)
        if code != g.OK:
            raise Failure("the build could not be started for a look, which says nothing about the build. %s" % line)
        self.record["launch"] = "started once and stayed up" + ("" if self.platform == "android" else " (a simulator build of the same commit)")

    def held_by_store(self):
        """Whether the store already holds the build: an upload that finished
        in a run that died must not be sent again."""
        number = self.record["build"]["number"]
        if self.platform == "ios":
            return self.store.build(self.args.version, number) is not None
        state, _ = self.store.release_of(number)
        return state is not None

    def upload(self):
        b = self.record["build"]
        if not self.out.dry and self.held_by_store():
            say("the store already holds build %s: not uploading it again" % b["number"])
            return
        which = ["--path", b["artifact"]] if b.get("where") == "machine" else ["--id", b.get("id", "(the build)")]
        self.expo.do("upload the build to the store", "submit", "-p", self.platform, "-e", self.mob["profiles"]["submit"],
                     *which, "--non-interactive", "--wait", parse=False)

    def review(self):
        number = self.record["build"].get("number", "(the build)")
        if self.platform == "ios":
            self.store.send(self.args.version, number, self.notes, self.review_notes)
        else:
            self.store.send(self.args.version, number, self.notes)

    def verify(self):
        if self.out.dry:
            say("would: ask the store whether the build is in its review queue, and report only what it says")
            return
        code, line = stores.verify(self.mob, self.platform, self.args.version, self.record["build"]["number"])
        self.record["store"] = line
        if code != g.OK:
            raise Failure(line)

    def go(self):
        for stage in STAGES:
            if stage in self.record["done"]:
                say("%s: done in an earlier run" % stage)
                continue
            try:
                getattr(self, stage)()
            except (Failure, Refusal) as why:
                if not self.out.dry:
                    self.save()
                g.answer("STOPPED at %s: %s. Finished before it: %s. Carry on with --resume once the cause is dealt with"
                         % (stage, why, ", ".join(self.record["done"]) or "nothing"))
                return g.FAILED
            if not self.out.dry:
                self.record["done"].append(stage)
                self.save()
        if self.out.dry:
            g.answer("DRY RUN, nothing changed: would build, start, upload and send %s %s for review" % (self.platform, self.args.version))
            return g.OK
        launched = self.record.get("launch", "")
        g.answer("%s; %s" % (self.record["store"], launched))
        return g.OK


def read_text(path):
    try:
        with open(path) as fh:
            return fh.read().strip()
    except OSError:
        raise Refusal("there is no file at %s" % path)


def cmd_run(args):
    repo = g.find_repo()
    cfg = g.load_config(repo)
    g.load_access(cfg)
    run = Run(args, repo, cfg, g.Outside(dry=args.dry_run))
    lock = g.only_one(os.path.join(run.state, "mobile-%s.lock" % run.platform))

    def body():
        run.take_up()
        run.look_before()
        code = run.go()
        if not args.dry_run:
            m.report_left(run.tree)
        return code

    try:
        if args.dry_run:
            return body()
        return g.recorded(os.path.join(run.state, "mobile-%s.state" % run.platform), "store build %s %s" % (run.platform, run.commit),
                          lambda: g.main(body))
    finally:
        lock.close()


def cmd_status(args):
    cfg = g.load_config(g.find_repo())
    state = g.state_dir(cfg)
    fields = g.read_state(os.path.join(state, "mobile-%s.state" % args.platform))
    try:
        with open(os.path.join(state, "mobile-%s.json" % args.platform)) as fh:
            record = json.load(fh)
    except (OSError, ValueError):
        record = {}
    g.answer(" ".join("%s=%s" % (k, fields[k]) for k in ("state", "what", "code", "signal", "started", "finished") if k in fields))
    if record:
        g.answer("commit=%s version=%s finished=%s" % (record.get("commit"), record.get("version"), ",".join(record.get("done", [])) or "nothing"))
    return g.OK


def cmd_built_from(args):
    repo = g.find_repo()
    mob = m.mobile_config(g.load_config(repo))
    expo = m.Expo(g.Outside(), os.path.join(repo, mob["app_dir"]))
    for platform in [args.platform] if args.platform else [p for p in m.PLATFORMS if p in mob]:
        rows = expo.ask("build:list", "--platform", platform, "--build-profile", mob["profiles"]["store"], "--app-version", args.version,
                        "--status", "finished", "--limit", "1", "--json", "--non-interactive")
        commit = m.first(rows).get("gitCommitHash")
        if not commit:
            raise Failure("Expo names no finished %s store build of version %s, or not the commit it was made from" % (platform, args.version))
        g.answer("%s %s" % (platform, commit))
    return g.OK


def parser():
    ap = argparse.ArgumentParser(prog="store_build.py", description="Build an app, start it once, and send it for review.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--platform", required=True, choices=m.PLATFORMS)
    r.add_argument("--commit", required=True)
    r.add_argument("--version", required=True)
    r.add_argument("--tree", required=True)
    r.add_argument("--notes-file", required=True)
    r.add_argument("--review-notes-file")
    r.add_argument("--resume", action="store_true")
    r.add_argument("--skip-launch-check", action="store_true")
    r.add_argument("--dry-run", action="store_true")
    m.add_server_arguments(r)
    r.set_defaults(fn=cmd_run)
    s = sub.add_parser("status")
    s.add_argument("--platform", required=True, choices=m.PLATFORMS)
    s.set_defaults(fn=cmd_status)
    b = sub.add_parser("built-from")
    b.add_argument("--version", required=True)
    b.add_argument("--platform", choices=m.PLATFORMS)
    b.set_defaults(fn=cmd_built_from)
    return ap


if __name__ == "__main__":
    args = parser().parse_args()
    sys.exit(g.main(lambda: args.fn(args)))
