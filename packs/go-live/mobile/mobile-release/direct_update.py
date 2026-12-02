#!/usr/bin/env python3
"""direct_update: send the app's own code straight to installed apps.

No store is involved, so it is fast, and it has hard limits: it carries only
the app's own code and pictures, and it reaches only the installed versions it
is published for. The playbook's page direct-update.md says when it fits.

  publish --commit C --tree T --message M --store-build-paths "GLOBS"
          [--runtimes "1.4.0 1.3.2"] (--stage | --server-runs R | --no-server)
          [--dry-run]
          Pack the app's code once, then publish that one pack for each
          version named, one platform at a time. With --stage it goes to a
          branch no phone reads, to be made live later in seconds. Refused
          for a version whose store build Expo cannot name, or when anything
          under the store-build paths changed since that build was made.
  promote --message M (--server-runs R | --no-server) [--dry-run]
          Make a staged update live: the same packs, not new ones. Refused
          unless every version and platform the publish was for was staged.
  probe   [--runtimes "..."]
          Ask Expo's update service what a phone on each version gets right
          now, the way a phone asks. With a publish on record, the answer
          must be that publish:
            SERVED <version> <platform>: update <id>        0  (every one)
            NOT SERVED <version> <platform>: <why>          3
            (could not ask)                                 1
  status  What the last publish on this machine reached.

"Published" is what this tool did. "Served" is what Expo answers a phone, and
only that may be reported as delivered.
"""

import argparse
import email
import fnmatch
import glob
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mobile as m  # noqa: E402
from mobile import Failure, Refusal, g, say  # noqa: E402


def update_config(mob):
    if "update" not in mob:
        raise Refusal("the pack configuration has no mobile.update section")
    return dict(mob["update"], dist=mob["update"].get("dist", "dist"))


def record_path(cfg):
    return os.path.join(g.state_dir(cfg), "mobile-update.json")


def load_record(cfg):
    try:
        with open(record_path(cfg)) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def save_record(cfg, record):
    os.makedirs(g.state_dir(cfg), exist_ok=True)
    tmp = record_path(cfg) + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(record, fh, indent=2, sort_keys=True)
    os.replace(tmp, record_path(cfg))


def channels(expo):
    """Which branches each channel reads. The answer's layout is not in Expo's
    documentation, so anything that cannot be read as expected is a refusal."""
    try:
        got = expo.ask("channel:list", "--json", "--non-interactive")
    except Failure as why:
        raise Refusal("could not read which branch each channel reads: %s" % why)
    rows = got.get("currentPage") if isinstance(got, dict) else got
    if not isinstance(rows, list) or not all(isinstance(r, dict) and "name" in r for r in rows):
        raise Refusal("could not read which branch each channel reads: Expo's answer is not in the layout this tool knows")
    return {r["name"]: [b.get("name") for b in r.get("updateBranches") or []] for r in rows}


def variables_set(expo, up, app):
    """The app's settings for production are kept at Expo and put into the
    pack when it is made. A pack made with the wrong ones points every phone
    at the wrong server, and nothing fails while it does."""
    needed = up.get("required_variables") or []
    if not needed:
        return
    listed = expo.out.read(["eas", "env:list", "--environment", up["environment"]], cwd=app)
    names = set(re.findall(r"(?m)^\s*([A-Z][A-Z0-9_]*)=", listed.stdout))   # names only: the values are never shown
    if listed.returncode != 0 or not names:
        raise Refusal("could not read the names of the settings Expo holds for %s" % up["environment"])
    missing = sorted(set(needed) - names)
    if missing:
        raise Refusal("Expo holds no %s setting named %s: the app would be packed without it" % (up["environment"], ", ".join(missing)))
    for path in sorted(glob.glob(os.path.join(app, ".env*"))):
        with open(path) as fh:
            local = set(re.findall(r"(?m)^\s*(?:export\s+)?([A-Z][A-Z0-9_]*)=", fh.read()))
        if local & set(needed):
            raise Refusal("%s sets %s on this machine, and a local value can take the place of production's: remove it from the tree"
                          % (os.path.basename(path), ", ".join(sorted(local & set(needed)))))


def installed_holds(expo, repo, mob, commit, runtimes, paths):
    """An update carries only the app's own code. Phones on a version run the
    store build of that version, and that build holds the native parts as they
    were at the commit it was made from. If anything only a store build can
    deliver has changed since, the update would run on a build that lacks it.
    Checked for every version, the one the commit declares included: its
    number may not have moved since a store-build path changed."""
    if not paths:
        say("note: no store-build paths were given, so nothing was compared with what installed apps hold")
        return
    for runtime in runtimes:
        for platform in m.PLATFORMS:
            rows = expo.ask("build:list", "--platform", platform, "--build-profile", mob["profiles"]["store"], "--app-version", runtime,
                            "--status", "finished", "--limit", "1", "--json", "--non-interactive",
                            why="could not ask Expo which commit version %s was built from" % runtime)
            built = m.first(rows).get("gitCommitHash")
            if not built:
                raise Refusal("Expo names no finished %s store build of version %s, so what phones on it hold cannot be known: "
                              "leave %s out (--runtimes)" % (platform, runtime, runtime))
            if g.git(repo, "cat-file", "-e", built + "^{commit}", check=False).returncode != 0:
                raise Refusal("version %s was built from %s, which this checkout does not have: fetch it first" % (runtime, built[:12]))
            changed = g.git(repo, "diff", "--name-only", built, commit).stdout.split()
            native = [f for f in changed if any(fnmatch.fnmatch(f, pattern) for pattern in paths)]
            if native:
                raise Refusal("since the %s store build of version %s (commit %s), %s changed, which only a store build can deliver: "
                              "an update would run on apps that lack it. Leave %s out (--runtimes), or send a store build"
                              % (platform, runtime, built[:12], ", ".join(native[:5]), runtime))
            say("%s %s: built from %s; nothing only a store build delivers has changed since" % (runtime, platform, built[:12]))


def cmd_publish(args):
    repo = g.find_repo()
    cfg = g.load_config(repo)
    mob = m.mobile_config(cfg)
    up = update_config(mob)
    out = g.Outside(dry=args.dry_run)
    commit = g.commit_of(repo, args.commit, "--commit")
    tree = os.path.abspath(args.tree)
    app = os.path.join(tree, mob["app_dir"])
    expo = m.Expo(out, app)
    branch = up["staging_branch"] if args.stage else up["branch"]
    lock = g.only_one(os.path.join(g.state_dir(cfg), "mobile-update.lock"))

    def body():
        m.tree_at(tree, commit, besides=[os.path.join(mob["app_dir"], up["dist"])])
        if not args.stage:
            say(m.server_landed(repo, commit, args))
        expo.signed_in()
        reads = channels(expo)
        if up["branch"] not in reads.get(up["channel"], []):
            raise Refusal("the channel %s does not read the branch %s: nobody would get this update" % (up["channel"], up["branch"]))
        readers = [name for name, branches in reads.items() if up["staging_branch"] in branches]
        if args.stage and readers:
            raise Refusal("the staging branch %s is read by the channel %s: staging there would reach phones" % (up["staging_branch"], ", ".join(readers)))
        variables_set(expo, up, app)

        # Which installed versions this is for.
        config_file = os.path.join(app, "app.json")
        original, current, by_version = None, None, False
        if os.path.isfile(config_file):
            with open(config_file) as fh:
                original = fh.read()
            expo_part = (json.loads(original).get("expo") or {})
            current = expo_part.get("version")
            by_version = isinstance(expo_part.get("runtimeVersion"), dict) and expo_part["runtimeVersion"].get("policy") == "appVersion"
        runtimes = args.runtimes.split() if args.runtimes else [current]
        if runtimes == [None]:
            raise Refusal("the app's version could not be read from app.json: name the version with --runtimes")
        if [r for r in runtimes if r != current] and not by_version:
            raise Refusal("an update can be published for another installed version only when the app's updates go by its "
                          "version (runtimeVersion policy appVersion in app.json). This app's do not: publish from a commit "
                          "of that version instead")
        installed_holds(expo, repo, mob, commit, runtimes, args.store_build_paths.split())

        old = load_record(cfg)
        same = bool(old) and (old.get("commit"), old.get("message"), old.get("branch")) == (commit, args.message, branch)
        record = old if same else {"commit": commit, "message": args.message, "branch": branch, "staged": bool(args.stage),
                                   "packed": False, "publishes": []}
        record["runtimes"] = runtimes
        dist = os.path.join(app, up["dist"])
        try:
            if record["packed"] and os.path.isfile(os.path.join(dist, "metadata.json")):
                say("the app's code was packed in an earlier run: publishing that same pack")
            else:
                # Once, and with production's settings. Every publish below sends this one pack.
                expo.do("pack the app's code for commit %s with the %s settings" % (commit[:12], up["environment"]),
                        "env:exec", up["environment"], up["export"], "--non-interactive", parse=False)
                if not out.dry and not os.path.isfile(os.path.join(dist, "metadata.json")):
                    raise Failure("the packing ended without an error but wrote no pack in %s" % up["dist"])
                if up.get("after_export"):
                    if out.dry:
                        say("would: run the project's own step on the pack (%s)" % up["after_export"])
                    else:
                        say("now: the project's own step on the pack")
                        if subprocess.run(up["after_export"], shell=True, cwd=app, env=dict(out.env, GOLIVE_COMMIT=commit)).returncode != 0:
                            raise Failure("the project's own step on the pack failed: nothing was published")
                if not out.dry:
                    record["packed"] = True
                    save_record(cfg, record)
            for runtime in runtimes:
                if original is not None and runtime != current and not out.dry:
                    doc = json.loads(original)
                    doc["expo"]["version"] = runtime   # the version is what says which installed apps take it
                    with open(config_file, "w") as fh:
                        json.dump(doc, fh, indent=2)
                for platform in m.PLATFORMS:
                    if any((p["runtime"], p["platform"]) == (runtime, platform) for p in record["publishes"]):
                        say("%s %s: published in an earlier run" % (runtime, platform))
                        continue
                    made = expo.do("publish for version %s, %s, on the branch %s" % (runtime, platform, branch), "update",
                                   "--branch", branch, "--environment", up["environment"], "--input-dir", up["dist"], "--skip-bundler",
                                   "-p", platform, "--message", "%s [rt %s]" % (args.message, runtime), "--json", "--non-interactive")
                    if made is None:
                        continue
                    row = m.first(made)
                    if not row.get("id") or not row.get("group"):
                        raise Failure("Expo's client did not say which update it published for %s %s: read its list before publishing again"
                                      % (runtime, platform))
                    if row.get("runtimeVersion") and row["runtimeVersion"] != runtime:
                        raise Failure("Expo published for version %s, not %s: nobody on %s gets it" % (row["runtimeVersion"], runtime, runtime))
                    record["publishes"].append({"runtime": runtime, "platform": platform, "id": row["id"], "group": row["group"],
                                                "live_id": None if args.stage else row["id"]})
                    save_record(cfg, record)
        finally:
            if original is not None and not out.dry:
                with open(config_file, "w") as fh:
                    fh.write(original)
        count = len(runtimes) * len(m.PLATFORMS)
        if not out.dry:
            m.report_left(tree, besides=[os.path.join(mob["app_dir"], up["dist"])])
        if out.dry:
            g.answer("DRY RUN, nothing changed: would publish %d updates on %s for %s" % (count, branch, ", ".join(runtimes)))
        elif args.stage:
            g.answer("STAGED %d updates on %s for %s: no phone reads that branch. Promote once the server side has landed"
                     % (count, branch, ", ".join(runtimes)))
        else:
            g.answer("PUBLISHED %d updates on %s for %s. Not yet known to be served: run probe" % (count, branch, ", ".join(runtimes)))
        return g.OK

    try:
        if args.dry_run:
            return body()
        return g.recorded(os.path.join(g.state_dir(cfg), "mobile-update.state"), "publish %s" % commit, lambda: g.main(body))
    finally:
        lock.close()


def cmd_promote(args):
    repo = g.find_repo()
    cfg = g.load_config(repo)
    mob = m.mobile_config(cfg)
    up = update_config(mob)
    out = g.Outside(dry=args.dry_run)
    expo = m.Expo(out, os.path.join(repo, mob["app_dir"]))
    record = load_record(cfg)
    # Only this release's own staged updates: a record left by another one is never made live.
    if not record or not record.get("staged") or record.get("message") != args.message:
        raise Refusal("there is no staged update with this message on this machine")
    staged = {(p["runtime"], p["platform"]) for p in record["publishes"]}
    missing = ["%s/%s" % pair for pair in ((r, p) for r in record.get("runtimes") or [] for p in m.PLATFORMS) if pair not in staged]
    if not record["publishes"] or missing or not record.get("runtimes"):
        # Part of a release made live is a release some phones get and others do not.
        raise Refusal("the staged publish did not finish (%s never staged): nothing of it is made live until all of it is. "
                      "Run the same publish again: it stages only what is missing" % (", ".join(missing) or "nothing"))
    say(m.server_landed(repo, record["commit"], args))
    expo.signed_in()
    lock = g.only_one(os.path.join(g.state_dir(cfg), "mobile-update.lock"))
    try:
        for p in record["publishes"]:
            if p.get("live_id"):
                say("%s %s: made live in an earlier run" % (p["runtime"], p["platform"]))
                continue
            made = expo.do("make the staged update for %s %s live on %s" % (p["runtime"], p["platform"], up["branch"]),
                           "update:republish", "--group", p["group"], "--destination-branch", up["branch"], "-p", p["platform"],
                           "--message", "%s [rt %s]" % (args.message, p["runtime"]), "--json", "--non-interactive")
            if made is None:
                continue
            row = m.first(made)
            if not row.get("id"):
                raise Failure("Expo's client did not say which update it made live for %s %s. Run promote again: what is done is not done twice"
                              % (p["runtime"], p["platform"]))
            p["live_id"] = row["id"]
            save_record(cfg, record)
    finally:
        lock.close()
    g.answer("DRY RUN, nothing changed" if out.dry else "PROMOTED %d updates to %s. Not yet known to be served: run probe"
             % (len(record["publishes"]), up["branch"]))
    return g.OK


def served(up, runtime, platform):
    """What Expo's update service answers a phone on this version: (update id
    or None, the answer's text, whether it tells phones to go back to the code
    they were installed with)."""
    req = urllib.request.Request(up["address"], headers={
        "expo-protocol-version": "1", "expo-platform": platform, "expo-runtime-version": runtime,
        "expo-channel-name": up["channel"], "accept": "multipart/mixed"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            kind, body, status = resp.headers.get("Content-Type", ""), resp.read(), resp.status
    except urllib.error.HTTPError as err:
        raise Failure("Expo's update service answered %d for %s %s" % (err.code, runtime, platform))
    except (urllib.error.URLError, OSError) as err:
        raise Failure("Expo's update service could not be reached (%s)" % type(err).__name__)
    if status == 204 or not body.strip():
        return None, "", False
    parts = {}
    if kind.startswith("multipart/"):
        message = email.message_from_bytes(b"Content-Type: " + kind.encode() + b"\r\n\r\n" + body)
        for part in message.walk():
            name = part.get_param("name", header="content-disposition")
            if name:
                parts[name] = part.get_payload(decode=True).decode(errors="replace")
    else:
        parts["manifest"] = body.decode(errors="replace")
    back = "rollBackToEmbedded" in parts.get("directive", "")
    try:
        manifest = json.loads(parts["manifest"]) if parts.get("manifest") else {}
    except ValueError:
        raise Failure("Expo's update service answered something that is not an update for %s %s" % (runtime, platform))
    return manifest.get("id"), parts.get("manifest", ""), back


def cmd_probe(args):
    repo = g.find_repo()
    cfg = g.load_config(repo)
    up = update_config(m.mobile_config(cfg))
    record = load_record(cfg)
    if args.runtimes:   # a plain look, with nothing expected
        for runtime in args.runtimes.split():
            for platform in m.PLATFORMS:
                uid, _, back = served(up, runtime, platform)
                g.answer("SERVES %s %s: %s" % (runtime, platform, "go back to the installed code" if back else uid or "nothing"))
        return g.OK
    if not record or not record.get("publishes"):
        raise Refusal("there is no publish on record on this machine: name versions with --runtimes for a plain look")
    bad = 0
    for p in record["publishes"]:
        label = "%s %s" % (p["runtime"], p["platform"])
        if not p.get("live_id"):
            g.answer("NOT SERVED %s: it is staged and was never made live" % label)
            bad += 1
            continue
        uid, text, back = served(up, p["runtime"], p["platform"])
        missing = [words for words in up.get("manifest_must_hold") or [] if words not in text]
        if back:
            why = "phones are told to go back to the code they were installed with"
        elif uid != p["live_id"]:
            why = "phones get %s, not this update: someone published after it, or it did not arrive" % (uid or "nothing")
        elif missing:
            why = "the update served does not hold %s: it was packed with the wrong settings" % ", ".join(missing)
        else:
            g.answer("SERVED %s: update %s" % (label, uid))
            continue
        g.answer("NOT SERVED %s: %s" % (label, why))
        bad += 1
    return g.REFUSED if bad else g.OK


def cmd_status(_args):
    cfg = g.load_config(g.find_repo())
    fields = g.read_state(os.path.join(g.state_dir(cfg), "mobile-update.state"))
    g.answer(" ".join("%s=%s" % (k, fields[k]) for k in ("state", "what", "code", "signal", "started", "finished") if k in fields))
    record = load_record(cfg)
    if record:
        g.answer("commit=%s branch=%s published=%s live=%s" % (
            record["commit"], record["branch"], ",".join("%s/%s" % (p["runtime"], p["platform"]) for p in record["publishes"]) or "nothing",
            ",".join("%s/%s" % (p["runtime"], p["platform"]) for p in record["publishes"] if p.get("live_id")) or "nothing"))
    return g.OK


def parser():
    ap = argparse.ArgumentParser(prog="direct_update.py", description="Send the app's own code straight to installed apps.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("publish")
    p.add_argument("--commit", required=True)
    p.add_argument("--tree", required=True)
    p.add_argument("--message", required=True)
    p.add_argument("--runtimes")
    p.add_argument("--store-build-paths", required=True,
                   help="the paths whose change only a store build delivers (release.mobile.store_build_paths), space-separated")
    p.add_argument("--stage", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    m.add_server_arguments(p)
    p.set_defaults(fn=cmd_publish)
    r = sub.add_parser("promote")
    r.add_argument("--message", required=True)
    r.add_argument("--dry-run", action="store_true")
    m.add_server_arguments(r)
    r.set_defaults(fn=cmd_promote)
    q = sub.add_parser("probe")
    q.add_argument("--runtimes")
    q.set_defaults(fn=cmd_probe)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    return ap


if __name__ == "__main__":
    args = parser().parse_args()
    sys.exit(g.main(lambda: args.fn(args)))
