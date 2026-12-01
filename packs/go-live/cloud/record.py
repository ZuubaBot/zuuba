#!/usr/bin/env python3
"""record: what to write down once an environment is set up.

  record.py --config FILE [--account NUMBER]

It reads the configuration file and nothing else: no call to the cloud is
made. It prints JSON with three parts, and writes no file itself:

  profile    what goes into the project's profile, under cloud and services
  names      the name of every thing setup makes: what the release commands,
             the readers and a person looking in the cloud's console need
  decision   the start of a decision record, as text

A worker puts the first and the last into the project as one change, with the
system map, the way the architect's hat says a choice is written down. Where
the record says <...>, the reasons come from the comparison the user chose
from: this tool does not know them.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402

BILLS_IDLE = [
    ("database", "The database: by the hour, plus its disk and its backups. A standby doubles it."),
    ("database", "The database's password: one stored secret, by the month."),
    ("cache", "The cache: by the hour."),
    ("services", "The load balancer: by the hour, and one public address for each of its two zones."),
    ("services", "Every running copy of a service: by the second, and a public address each."),
    ("exit", "The exit from the private network: by the hour, with a fixed public address."),
    ("door", "The operator's door to the database: one small machine, by the hour."),
    ("domain", "The domain's zone: by the month."),
]
CANNOT_UNDO = [
    ("database", "The database's encryption: it is on from creation, and could not have been added later without a rebuild."),
    ("database", "The region the data sits in."),
    ("storage", "The names of the file stores: shared with every customer of the cloud, and fixed once taken."),
    ("email_in", "Nothing on the main domain's mail was touched; incoming mail lives on its own sub-domain."),
]


def names(cfg, account):
    n = config.Names(cfg, account)
    out = {"settings_store": n.setting(""), "network": {"private_route_table": n.of("private")},
           "roles": {"release": n.of("release")} if cfg.get("deploy") else {}}
    if cfg.get("database"):
        out["database"] = n.of("db")
    if cfg.get("cache"):
        out["cache"] = n.of("cache")
    if cfg.get("services"):
        out["cluster"], out["load_balancer"] = n.base, n.of("lb")
        out["roles"]["start"] = n.of("start")
        out["services"] = {svc["name"]: {"service": n.of(svc["name"]), "task_family": n.of(svc["name"]),
                                         "registry": n.repository(svc["name"]), "container": svc["name"],
                                         "role": n.of(svc["name"]), "logs": n.log_group(svc["name"]),
                                         "host": svc["host"], "health_path": svc["health_path"]}
                           for svc in cfg["services"]}
    out["functions"] = {fn["name"]: {"function": n.of(fn["name"]), "role": n.of(fn["name"]),
                                     "logs": n.function_log_group(fn["name"])} for fn in cfg.get("functions", [])}
    out["storage"] = {spec["name"]: n.bucket(spec["name"]) for spec in cfg.get("storage", [])}
    return out


def profile(cfg, decision):
    cloud = {"provider": "aws", "region": cfg["region"]}
    if cfg.get("database"):
        cloud["database"] = {"choice": "managed PostgreSQL, run by the cloud provider", "decision": decision}
        cloud["backups"] = {"keeps_days": cfg["database"]["keeps_days"]}
    if cfg.get("cache"):
        cloud["cache"] = {"choice": "a managed cache, one node, run by the cloud provider", "decision": decision}
    services = {}
    if cfg.get("email_in"):
        services["email_in"] = {"choice": "the cloud provider's mail service, on a sub-domain of its own",
                                "decision": decision}
    return {"cloud": cloud, "services": services}


def has(cfg, part):
    if part == "exit":
        return cfg["network"]["exit"] != "none"
    if part == "door":
        return bool(cfg.get("database") and cfg["database"]["operator_door"])
    return bool(cfg.get(part))


def decision(cfg):
    lines = ["# Where %s runs: the %s environment" % (cfg["project"], cfg["environment"]), "",
             "## Decision", "",
             "<the choice, in the user's words, and the date they made it>", "",
             "Set up by Zuuba's go-live pack on Amazon Web Services, region %s:" % cfg["region"], ""]
    made = []
    if cfg.get("database"):
        db = cfg["database"]
        made.append("a PostgreSQL database run by the provider (%s), private, encrypted, %d days of backups%s"
                    % (db["size"], db["keeps_days"], ", with a standby" if db["standby"] else ""))
    if cfg.get("cache"):
        made.append("a cache of one node (%s)" % cfg["cache"]["size"])
    for svc in cfg.get("services", []):
        made.append("the %s service on %s: %d copies behind a load balancer" % (svc["name"], svc["host"], svc["copies"]))
    for fn in cfg.get("functions", []):
        made.append("the function %s%s" % (fn["name"], ", on the schedule %s" % fn["schedule"] if fn.get("schedule") else ""))
    for spec in cfg.get("storage", []):
        made.append("a store of files, %s" % spec["name"])
    if cfg.get("email_in"):
        made.append("incoming mail on %s" % cfg["email_in"]["domain"])
    made.append("a way out of the private network: %s" % cfg["network"]["exit"])
    lines += ["- %s" % m for m in made]
    lines += ["", "## Why", "", "<one line, then in full: from the comparison the user chose from>", "",
              "## Compared with", "", "<the candidates, and the date their pages were read>", "",
              "## What it costs", "", "<the monthly figure from the comparison, at the size expected>", "",
              "Billed even when nobody uses the product:", ""]
    lines += ["- %s" % text for part, text in BILLS_IDLE if has(cfg, part)]
    lines += ["", "## What cannot be undone", ""]
    lines += ["- %s" % text for part, text in CANNOT_UNDO if has(cfg, part)]
    lines += ["", "## What would make us look again", "", "<the measurement or the event>", ""]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--account", default="<account>")
    ap.add_argument("--decision", default="<path of the decision record>")
    args = ap.parse_args(argv)
    try:
        cfg = config.load(args.config)
    except (OSError, ValueError) as e:
        sys.stderr.write("%s\n" % e)
        return 2
    print(json.dumps({"ok": True, "profile": profile(cfg, args.decision), "names": names(cfg, args.account),
                      "left_to_you": ["cloud.backups.restore_record: a restore done once as a test, and written up",
                                      "cloud.security_review", "services.domain: whose account holds the domain",
                                      "services.email_out: the pack does not set up sending"],
                      "decision": decision(cfg)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
