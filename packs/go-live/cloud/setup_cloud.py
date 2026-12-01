#!/usr/bin/env python3
"""setup_cloud: set up one environment of the stack this pack supports, on
Amazon Web Services, from the pack's configuration file.

  setup_cloud.py --config FILE                 the plan: looks, changes nothing,
                                               prints every thing it would make
  setup_cloud.py --config FILE --offline       the plan without looking at all
                                               (no access needed)
  setup_cloud.py --config FILE --apply --account NUMBER
                                               make the changes, in that account
                                               and no other

  --access NAME    which of the client's own signed-in profiles to use
  --image TAG      the tag of an image already pushed, to start the services with
  --commands       also print each command, word for word

The plan is the default. Making changes takes two words: --apply, and the
number of the account, which must be the account the access belongs to.
Running it again is safe: it looks before it makes, and it never deletes.

Exit 0: done, or the plan is printed. 1: stopped on a failure, with what had
been made. 2: bad usage or configuration. 3: refused before changing anything
more, with the reason.
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import compute  # noqa: E402
import config  # noqa: E402
import foundation  # noqa: E402
from client import Cloud, CloudError, Refused  # noqa: E402


def steps(cfg, image):
    """The whole setup, in order. Each entry: a title, and what it runs."""
    f, k = foundation, compute
    has = lambda name: bool(cfg.get(name))   # noqa: E731
    return [
        ("What takes time, started first", [
            (has("services"), f.certificate), (has("email_in"), f.mail_identity)]),
        ("The private network: only the load balancer is public", [
            (True, f.private_network), (True, f.firewall)]),
        ("The database and the cache: started now, ready later", [
            (has("database"), f.database), (has("cache"), f.cache)]),
        ("File storage", [(True, f.storage)]),
        ("Logs, each with an end date", [(True, f.logs)]),
        ("Roles and the image registry", [(True, k.roles), (True, k.registry)]),
        ("The way out of the private network", [(True, k.exit_door), (True, k.operator_door)]),
        ("The load balancer and the domain's names", [(has("services"), k.load_balancer)]),
        ("The container cluster and the functions", [(has("services"), k.cluster), (True, k.functions)]),
        ("The database and the cache, once ready", [
            (has("database"), f.database_ready), (has("cache"), f.cache_ready),
            (has("database"), k.database_password_rights)]),
        ("Incoming mail", [(has("email_in"), k.mail_rule)]),
        ("Settings the pack fills in", [(True, f.write_settings)]),
        ("Settings only you can supply", [(True, required_settings)]),
        ("Services", [(has("services"), lambda c, cfg, s, n: k.services(c, cfg, s, n, image))]),
    ]


def required_settings(c, cfg, s, n):
    """Checked here, before any service is started, and again by
    check_settings.py before each release: never found out from a failed start."""
    absent = foundation.missing_settings(c, cfg, n, cfg["settings"]["required"])
    if absent is None:
        c.info("needed in the store: %s" % (", ".join(cfg["settings"]["required"]) or "none"))
    elif absent:
        c.wait_for("these settings, which only you can put in the store: %s" % ", ".join(absent))
    else:
        c.info("all there (%d)" % len(cfg["settings"]["required"]))


def run(c, cfg, expected, image, s):
    s["run"] = str(int(time.time()))
    c.step("1. Who and where")
    foundation.account(c, cfg, s, expected)
    n = config.Names(cfg, s["account"])
    c.info("account %s, region %s, project %s, environment %s" % (s["account"], cfg["region"], n.project, n.environment))
    foundation.default_network(c, cfg, s)
    if cfg.get("domain"):
        foundation.zone(c, cfg, s)
    used, limit, sums = config.connections(cfg)
    if cfg.get("database"):
        c.info("database connections: at most %d of %d (%s)" % (used, limit, sums or "nothing connects"))
    c.note("A warning on the bill is not set up by this pack. Set one in the cloud's billing pages before applying.")
    for number, (title, parts) in enumerate(steps(cfg, image), 2):
        if not any(wanted for wanted, _fn in parts):
            continue
        c.step("%d. %s" % (number, title))
        s["step"] = title
        before = len(c.lines)
        for wanted, fn in parts:
            if wanted:
                fn(c, cfg, s, n)
        if len(c.lines) == before:
            c.info("nothing to do")


def summary(c, applied):
    out = c.out
    billed = [(line["what"], line["bills"]) for line in c.lines if line["bills"]]
    if billed:
        out.write("\nBills while idle, among what is %s above:\n" % ("made" if applied else "planned"))
        for what, why in billed:
            out.write("    - %s: %s\n" % (what, why))
    if c.waiting:
        out.write("\nNot finished. Waiting on:\n")
        for item in c.waiting:
            out.write("    - %s\n" % item)
    if c.notes:
        out.write("\nTo know:\n")
        for item in c.notes:
            out.write("    - %s\n" % item)
    out.write("\n%s: %d to create, %d to change, %d kept as they are (put again, no effect if already so), %d to delete.\n"
              % ("Done" if applied else "Plan", c.count("create"), c.count("change"), c.count("ensure"), c.count("delete")))
    if not applied:
        out.write("Nothing was changed. To make these changes: the same command with --apply --account "
                  "and the account's number.\n")


def stopped(c, s, error):
    """Say what stopped the run and what it had made, so nothing half made is left unsaid."""
    out = c.out
    out.write("\nSTOPPED in \"%s\": %s\n" % (s.get("step", "Who and where"), error))
    if isinstance(error, CloudError):
        out.write("    the command: %s %s\n" % (c.exe, " ".join(error.args_)))
        if error.args_[1] == "wait":
            out.write("    This is a wait that ran out, not a fault. Run the same command again later.\n")
    made = c.made()
    out.write("Made or changed in this run before it stopped (%d):\n" % len(made))
    for line in made:
        out.write("    - %s %s\n" % (line["kind"], line["what"]))
    half = [line for line in c.lines if not line["done"]]
    if c.apply and half:
        out.write("May be half made, look at it first: %s\n" % half[-1]["what"])
    out.write("Nothing was undone and nothing was deleted. The plan shows what is left; "
              "running again carries on from here.\n")


def parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--account")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--access")
    ap.add_argument("--image")
    ap.add_argument("--commands", action="store_true")
    return ap


def start(args, what):
    """Shared by every tool: read the file, refuse a bad pair of words."""
    try:
        cfg = config.load(args.config)
    except (OSError, ValueError) as e:
        sys.stderr.write("%s\n" % e)
        raise SystemExit(2)
    if args.apply and (not args.account or args.offline):
        sys.stderr.write("--apply needs --account with the account's number, and cannot go with --offline\n")
        raise SystemExit(2)
    c = Cloud(cfg["region"], access=args.access, apply=args.apply, offline=args.offline, show_commands=args.commands)
    c.out.write("%s for %s, environment %s. %s\n" % (
        what, cfg["project"], cfg["environment"],
        "CHANGES ARE BEING MADE." if args.apply else "This is a plan: nothing is changed."))
    return cfg, c


def main(argv=None):
    args = parser().parse_args(argv)
    cfg, c = start(args, "Setup")
    s = {}
    try:
        run(c, cfg, args.account, args.image, s)
    except Refused as e:
        stopped(c, s, "refused: %s" % e)
        return 3
    except CloudError as e:
        stopped(c, s, e)
        return 1
    summary(c, args.apply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
