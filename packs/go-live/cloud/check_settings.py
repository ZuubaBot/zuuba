#!/usr/bin/env python3
"""check_settings: are the settings a release needs in the store?

  check_settings.py --config FILE [--access NAME]

Run it before a release, not after: a container is refused its start while a
setting it is handed is missing, and a release that finds that out has already
begun. It reads names only. No value is ever read, so none can be printed.

Prints JSON. Exit 0: every setting is there. 3: at least one is missing (they
are listed). 1: the store could not be read. 2: bad usage or configuration.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
import foundation  # noqa: E402
from client import Cloud, CloudError  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--access")
    args = ap.parse_args(argv)
    try:
        cfg = config.load(args.config)
    except (OSError, ValueError) as e:
        sys.stderr.write("%s\n" % e)
        return 2
    c = Cloud(cfg["region"], access=args.access)
    try:
        account = c.look("sts", "get-caller-identity")["Account"]
        n = config.Names(cfg, account)
        wanted = sorted(set(cfg["settings"]["required"]) | set(cfg["settings"]["write"]))
        missing = foundation.missing_settings(c, cfg, n, wanted)
    except CloudError as e:
        print(json.dumps({"ok": False, "error": "the settings store could not be read: %s" % e}))
        return 1
    blocked = {svc["name"]: [x for x in svc.get("settings", []) if x in missing] for svc in cfg.get("services", [])}
    answer = {"ok": True, "ready": not missing, "store": n.setting(""), "checked": len(wanted),
              "missing": [{"name": x, "who_sets_it": "you" if x in cfg["settings"]["required"] else "setup"}
                          for x in missing],
              "cannot_start": sorted(name for name, lacks in blocked.items() if lacks)}
    print(json.dumps(answer, indent=2))
    return 0 if not missing else 3


if __name__ == "__main__":
    sys.exit(main())
