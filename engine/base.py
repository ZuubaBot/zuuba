"""base: the small things every engine module uses."""

import datetime as dt
import json
import os
import re
import subprocess
import sys


def out(obj):
    json.dump(obj, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


def fail(msg, code=1):
    out({"ok": False, "error": msg})
    sys.exit(code)


def sh(args, cwd=None, check=True, env=None):
    p = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError("%s failed (%d): %s" % (" ".join(args[:3]), p.returncode, p.stderr.strip()[:400]))
    return p


def env_int(name, default):
    raw = os.environ.get(name, "")
    if raw == "":
        return default
    if not raw.isdigit():
        fail("%s must be a whole number, got %r" % (name, raw), 2)
    return int(raw)


def now_utc():
    override = os.environ.get("ZUUBA_TEST_NOW")  # tests only
    if override:
        return dt.datetime.fromisoformat(override)
    return dt.datetime.now(dt.timezone.utc)


def read_json(path, default=None):
    """The file as a dict; `default` (or {}) when it is missing or broken."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else ({} if default is None else default)
    except (OSError, ValueError):
        return {} if default is None else default


def write_json(path, data):
    """Whole or not at all: a reader never sees half a file. The name it is
    written under is this process's own, so two commands saving the same file
    at the same moment do not trip over each other."""
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)


def session_message(kind, name, body):
    """One literal, single-line title followed by the session's message."""
    title = " ".join(str(name).split())[:200]
    return ("**%s - %s**\n\n%s" % (kind, title, body.strip())).rstrip()


def manager_message(kind, name, body):
    """Keep a manager-authored session heading when the report names its own subject."""
    first = body.strip().split("\n", 1)[0]
    if re.fullmatch(r"\*\*[A-Za-z][A-Za-z ]{0,39} - .{1,200}\*\*", first):
        return body.strip()
    return session_message(kind, name, body)
