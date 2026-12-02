"""mobile: what the mobile release's tools share.

The toolchain is Expo's: its build service, its submission service and its
update service, driven through its command-line client, `eas`. Everything that
is one project's own is in the `mobile` section of .zuuba/go-live.json.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# golive.py sits beside these files when a project copies both folders into
# one, and in the release folder inside the pack.
for _place in (HERE, os.path.join(HERE, "..", "..", "release")):
    if os.path.isfile(os.path.join(_place, "golive.py")):
        sys.path.insert(0, os.path.abspath(_place))
        break
import golive as g  # noqa: E402
from golive import Failure, Refusal, say  # noqa: E402

PLATFORMS = ("ios", "android")
TEXT, TEXTS, OBJECT, NUMBER = g.TEXT, g.TEXTS, g.OBJECT, g.NUMBER


def mobile_config(cfg):
    """The `mobile` section, checked."""
    mob, errors = cfg.get("mobile"), []
    if mob is None:
        raise Refusal("the pack configuration has no `mobile` section")
    g.check_keys(mob, "mobile", {"app_dir": TEXT, "profiles": OBJECT},
                 {"ios": OBJECT, "android": OBJECT, "launch_check": OBJECT, "update": OBJECT}, errors)
    g.check_keys(mob.get("profiles", {}), "mobile.profiles", {"store": TEXT, "submit": TEXT}, {"simulator": TEXT}, errors)
    if "ios" in mob:
        g.check_keys(mob["ios"], "mobile.ios", {"app_id": TEXT, "bundle_id": TEXT, "locale": TEXT},
                     {"build_on": lambda v: v in ("expo", "machine")}, errors)
    if "android" in mob:
        g.check_keys(mob["android"], "mobile.android", {"package": TEXT, "locale": TEXT, "track": TEXT},
                     {"activity": TEXT, "emulator": TEXT}, errors)
    g.check_keys(mob.get("launch_check", {}), "mobile.launch_check", {}, {"seconds": NUMBER, "ready_line": TEXT}, errors)
    if "update" in mob:
        g.check_keys(mob["update"], "mobile.update", {
            "branch": TEXT, "staging_branch": TEXT, "channel": TEXT, "environment": TEXT, "address": TEXT, "export": TEXT,
        }, {"dist": TEXT, "after_export": TEXT, "required_variables": TEXTS, "manifest_must_hold": TEXTS}, errors)
    if errors:
        raise Refusal("the pack configuration is not usable: " + "; ".join(errors))
    return mob


def platform_config(mob, platform):
    if platform not in mob:
        raise Refusal("the pack configuration has no mobile.%s section" % platform)
    return mob[platform]


def tree_at(tree, commit, besides=()):
    """The tree the app is built from must be exactly the commit, with nothing
    uncommitted in it: Expo's tools pack up the working files, not the commit.
    `besides` names folders this tool itself writes there."""
    head = g.git(tree, "rev-parse", "HEAD", check=False)
    if head.returncode != 0:
        raise Refusal("%s is not a checkout" % tree)
    if head.stdout.strip() != commit:
        raise Refusal("the tree at %s is at %s, not at the commit to release, %s" % (tree, head.stdout.strip()[:12], commit[:12]))
    dirty = "\n".join(line for line in g.git(tree, "status", "--porcelain").stdout.splitlines()
                      if line.strip() and not any(line[3:].startswith(folder.rstrip("/") + "/") for folder in besides))
    if dirty:
        raise Refusal("the tree at %s has files that are not committed (%s): what is built must be exactly the commit"
                      % (tree, ", ".join(line[3:] for line in dirty.splitlines()[:5])))


def report_left(tree, besides=()):
    """What the build left changed in the tree, said by name. A build of the
    app can stamp files in the tree it was given, and one such file has held a
    secret: a session that later commits the tree would publish it."""
    p = g.git(tree, "status", "--porcelain", check=False)
    left = [line[3:] for line in p.stdout.splitlines()
            if line.strip() and not any(line[3:].startswith(folder.rstrip("/") + "/") for folder in besides)]
    if left:
        say("note: the run left files changed in the tree (%s). Never commit them: such a file can hold a secret. "
            "Leave them for the user, and say so in the report" % ", ".join(left[:10]))
    return left


def server_landed(repo, commit, args):
    """The apps go out after the server they call, never before. An app that
    reaches a phone first calls something production does not have, and an app
    on a phone cannot be taken back."""
    if args.no_server:
        return "this product has no server side"
    if not args.server_runs:
        raise Refusal("say what production runs with --server-runs <commit> (what the project's `running` command "
                      "prints), or --no-server for a product with no server side")
    runs = g.commit_of(repo, args.server_runs, "--server-runs")
    if not g.is_ancestor(repo, commit, runs):
        raise Refusal("production runs %s, which does not contain commit %s: release the server side first"
                      % (runs[:12], commit[:12]))
    return "production runs %s, which contains this commit" % runs[:12]


def add_server_arguments(parser):
    parser.add_argument("--server-runs", help="the commit production runs now")
    parser.add_argument("--no-server", action="store_true", help="the product has no server side")


class Expo:
    """Expo's command-line client, run in the app's folder of one tree."""

    def __init__(self, out, cwd):
        self.out, self.cwd = out, cwd

    def signed_in(self):
        if self.out.read(["eas", "whoami"], cwd=self.cwd).returncode != 0:
            raise Refusal("this machine is not signed in to Expo")

    def ask(self, *args, why="could not ask Expo"):
        return self.out.read_json(["eas"] + list(args), cwd=self.cwd, why=why)

    def do(self, what, *args, parse=True, env=None):
        """A command that changes something. With parse, its answer is JSON:
        Expo's client prints JSON on stdout and everything else on stderr."""
        p = self.out.change(what, ["eas"] + list(args), cwd=self.cwd, env=env)
        if p is None or not parse:
            return p
        try:
            return json.loads(p.stdout)
        except ValueError:
            raise Failure("%s: Expo's client ended without an error but printed no JSON: ask Expo what happened "
                          "before doing it again" % what)


def first(rows):
    """Expo's client answers with a list for some commands and one object for
    others, and neither shape is in its documentation. Take either."""
    if isinstance(rows, list):
        return rows[0] if rows else {}
    return rows if isinstance(rows, dict) else {}
