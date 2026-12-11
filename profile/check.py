#!/usr/bin/env python3
"""check: is this file a valid Zuuba profile?

  python3 profile/check.py PROFILE [--machine FILE] [--partial]

  PROFILE          a project's profile (profile/schema.json is the format)
  --machine FILE   also check one machine's file against that profile
                   (profile/machine.schema.json)
  --partial        check only the answers that are present, for a file that is
                   not a whole profile (profile/defaults.json)

Prints JSON: {"ok": true|false, "errors": [...]}, one sentence per error,
each starting with where it is (reach.quiet_hours.from: ...).
Exit 0 = valid; 1 = not valid; 2 = bad usage, or a file that cannot be read.

Standard library only, and it runs on Python 3.9: the Python a Mac ships with
is what runs the engine's background jobs.

Two passes. The schema pass covers what one answer may look like. The cross
checks cover what the schema cannot say: answers that must agree with each
other. The schema files use a fixed set of JSON Schema keywords (KEYWORDS); a
schema that uses any other is refused, so no rule in it is skipped unnoticed.
"""

import argparse
import difflib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE_SCHEMA = os.path.join(HERE, "schema.json")
MACHINE_SCHEMA = os.path.join(HERE, "machine.schema.json")

# Keywords that hold a rule, and those that only describe.
RULES = {"type", "const", "enum", "pattern", "minLength", "minimum", "maximum", "exclusiveMinimum",
         "properties", "required", "additionalProperties", "propertyNames", "minProperties",
         "items", "minItems", "uniqueItems", "$ref"}
NOTES = {"$schema", "$defs", "title", "description", "deprecated"}   # deprecated: README.md, "Changing the format"
KEYWORDS = RULES | NOTES


class Unreadable(Exception):
    pass


def parse_json(text, label):
    """`text` as data. A key written twice in one object is an error: JSON
    readers keep the last one silently, which hides a hand edit."""
    def pairs(items):
        seen = {}
        for key, value in items:
            if key in seen:
                raise Unreadable("%s: \"%s\" is written twice in the same block" % (label, key))
            seen[key] = value
        return seen
    try:
        return json.loads(text, object_pairs_hook=pairs)
    except ValueError as e:
        raise Unreadable("%s: is not valid JSON (%s)" % (label, e))


def load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as e:
        raise Unreadable("%s: cannot be read (%s)" % (path, e.strerror or e))
    return parse_json(text, path)


def unsupported(schema, where="schema"):
    """Every keyword in `schema` this checker does not enforce or know."""
    found = []
    if not isinstance(schema, dict):
        return ["%s: must be an object" % where]
    for key, value in schema.items():
        if key not in KEYWORDS:
            found.append("%s: uses \"%s\", which this checker does not enforce" % (where, key))
        if key in ("properties", "$defs") and isinstance(value, dict):
            for name, sub in value.items():
                found += unsupported(sub, "%s.%s.%s" % (where, key, name))
        elif key in ("items", "propertyNames") or (key == "additionalProperties" and not isinstance(value, bool)):
            found += unsupported(value, "%s.%s" % (where, key))
    return found


def is_type(value, name):
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "boolean":
        return isinstance(value, bool)
    # True and False are numbers to Python, never to a profile.
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return False


WORDS = {"object": "a block of settings", "array": "a list", "string": "text", "boolean": "true or false",
         "integer": "a whole number", "number": "a number"}


def show(value):
    text = json.dumps(value)
    return text if len(text) <= 60 else text[:57] + "..."


def at(where, key=None):
    """The name of a place in the file, as the errors print it."""
    if key is None:
        return where or "the file"
    return "%s.%s" % (where, key) if where else key


def resolve(schema, root):
    ref = schema.get("$ref")
    if ref is None:
        return None
    node = root
    for part in ref.lstrip("#/").split("/"):
        node = node[part]
    return node


def validate(value, schema, root, where, partial, errors):
    """Append to `errors` every way `value` breaks `schema`. With `partial`,
    answers that are missing are not errors."""
    target = resolve(schema, root)
    if target is not None:
        validate(value, target, root, where, partial, errors)
    expects = schema.get("description") or ""
    if "type" in schema and not is_type(value, schema["type"]):
        errors.append("%s: must be %s, not %s" % (at(where), WORDS[schema["type"]], show(value)))
        return
    if "const" in schema and (value != schema["const"] or isinstance(value, bool) != isinstance(schema["const"], bool)):
        errors.append("%s: must be %s" % (where, show(schema["const"])))
    if "enum" in schema and value not in schema["enum"]:
        errors.append("%s: %s is not one of %s" % (where, show(value), ", ".join(show(v) for v in schema["enum"])))
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            errors.append("%s: must not be empty" % where)
        elif "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append("%s: %s does not fit. Expected: %s" % (where, show(value), expects or schema["pattern"]))
    if is_type(value, "number"):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append("%s: %s is under the lowest allowed, %s" % (where, show(value), schema["minimum"]))
        if "maximum" in schema and value > schema["maximum"]:
            errors.append("%s: %s is over the highest allowed, %s" % (where, show(value), schema["maximum"]))
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            errors.append("%s: must be more than %s" % (where, schema["exclusiveMinimum"]))
    if isinstance(value, dict):
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        if not partial:
            for key in schema.get("required", []):
                if key not in value:
                    errors.append("%s: is missing" % at(where, key))
            if len(value) < schema.get("minProperties", 0):
                errors.append("%s: needs at least %d entries" % (where, schema["minProperties"]))
        for key, sub in value.items():
            here = at(where, key)
            if "propertyNames" in schema:
                validate(key, schema["propertyNames"], root, here + " (the name)", partial, errors)
            if key in props:
                validate(sub, props[key], root, here, partial, errors)
            elif extra is False:
                close = difflib.get_close_matches(key, list(props), n=1)
                errors.append("%s: is not a setting Zuuba knows%s" % (here, " (did you mean %s?)" % close[0] if close else ""))
            elif isinstance(extra, dict):
                validate(sub, extra, root, here, partial, errors)
    if isinstance(value, list):
        if not partial and len(value) < schema.get("minItems", 0):
            errors.append("%s: needs at least %d" % (where, schema["minItems"]))
        if schema.get("uniqueItems") and len({json.dumps(v, sort_keys=True) for v in value}) != len(value):
            errors.append("%s: lists the same thing twice" % where)
        if "items" in schema:
            for i, item in enumerate(value):
                validate(item, schema["items"], root, "%s[%d]" % (where, i), partial, errors)


def check_against(data, schema_path, partial=False):
    schema = load_json(schema_path)
    problems = unsupported(schema, os.path.basename(schema_path))
    if problems:
        raise Unreadable("; ".join(problems))
    errors = []
    validate(data, schema, schema, "", partial, errors)
    return errors


def known_timezone(name):
    """True, False, or None when this machine has no time zone data to ask."""
    try:
        import zoneinfo
    except ImportError:  # Python 3.8 and older
        return None
    try:
        zoneinfo.ZoneInfo("UTC")
    except Exception:
        return None
    try:
        zoneinfo.ZoneInfo(name)
        return True
    except Exception:
        return False


def windows(profile):
    yield "reach.quiet_hours", profile["reach"]["quiet_hours"]
    for key in ("windows", "never"):
        for i, w in enumerate(profile["release"][key]):
            yield "release.%s[%d]" % (key, i), w


def cross_checks(p):
    """What a whole, schema-valid profile must also satisfy."""
    errors = []
    if known_timezone(p["reach"]["timezone"]) is False:
        errors.append("reach.timezone: \"%s\" is not a time zone this machine knows; use an IANA name such as "
                      "Europe/Lisbon" % p["reach"]["timezone"])
    for where, w in windows(p):
        if w["from"] == w["to"]:
            errors.append("%s: starts and ends at %s, so it covers nothing" % (where, w["from"]))

    m = p["machines"]
    names = [x["name"] for x in m["list"]]
    for name in sorted({n for n in names if names.count(n) > 1}):
        errors.append("machines.list: two machines are named %s" % name)
    if m["in_charge"] not in names:
        errors.append("machines.in_charge: %s is not in machines.list (%s)" % (m["in_charge"], ", ".join(names)))
    if m["takeover_minutes"] < 2 * m["watch_minutes"]:
        errors.append("machines.takeover_minutes: must be at least twice watch_minutes (%d), or one late check "
                      "moves the manager" % m["watch_minutes"])

    ai = p["budget"]["ai"]
    if not ai["worker_warn"] < ai["worker_cap"]:
        errors.append("budget.ai.worker_warn: must be under worker_cap (%s)" % ai["worker_cap"])
    if ai["worker_cap"] > ai["day"]:
        errors.append("budget.ai.worker_cap: must not be over the daily cap (%s)" % ai["day"])
    for i, x in enumerate(m["list"]):
        if x.get("ai_day_budget", 0) > ai["day"]:
            errors.append("machines.list[%d].ai_day_budget: must not be over the daily cap (%s)" % (i, ai["day"]))

    bill = p["budget"].get("cloud_bill", {})
    if ("monthly_limit" in bill) != ("currency" in bill):
        errors.append("budget.cloud_bill: monthly_limit and currency go together; give both or neither")

    guards = [g["name"] for g in p["code_home"]["merge"]["guards"]]
    for name in sorted({n for n in guards if guards.count(n) > 1}):
        errors.append("code_home.merge.guards: two guards are named %s" % name)

    mobile = p["release"]["mobile"]
    if mobile["enabled"] and not mobile.get("platforms"):
        errors.append("release.mobile.platforms: is needed when mobile is enabled")
    if mobile["enabled"] and "mobile_release" not in p["routing"]["procedures"]:
        errors.append("routing.procedures.mobile_release: is needed when mobile is enabled")

    mk = p["marketing"]
    if mk["drafts_announcements"]:
        for key in ("audience", "approver", "max_per_week"):
            if key not in mk:
                errors.append("marketing.%s: is needed when Zuuba drafts announcements" % key)
        for key in ("announcement_draft", "announcement_send"):
            if key not in p["routing"]["procedures"]:
                errors.append("routing.procedures.%s: is needed when Zuuba drafts announcements" % key)
        if "announcements" not in p["code_home"]["documents"]:
            errors.append("code_home.documents.announcements: is needed when Zuuba drafts announcements")

    stages = p["ai_tool"].get("stages")
    if stages and stages["on"]:
        missing = [s for s in ("plan", "build", "review") if s not in stages]
        if missing:
            errors.append("ai_tool.stages.on: staged mode is on, but %s %s not set"
                          % (", ".join(missing), "is" if len(missing) == 1 else "are"))
    return errors


def check_profile(profile, partial=False):
    errors = check_against(profile, PROFILE_SCHEMA, partial)
    # The cross checks read answers by name, so they need a whole profile
    # that already has the right shape.
    if not errors and not partial:
        errors = cross_checks(profile)
    return errors


def check_machine(machine, profile):
    errors = ["machine file: " + e for e in check_against(machine, MACHINE_SCHEMA)]
    if errors:
        return errors
    if machine["project"] != profile["project"]["slug"]:
        errors.append("machine file: project is %s, but the profile is for %s"
                      % (machine["project"], profile["project"]["slug"]))
    names = [x["name"] for x in profile["machines"]["list"]]
    if machine["name"] not in names:
        errors.append("machine file: name is %s, which is not in the profile's machines.list (%s)"
                      % (machine["name"], ", ".join(names)))
    return errors


def main(argv):
    ap = argparse.ArgumentParser(prog="check", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("profile")
    ap.add_argument("--machine")
    ap.add_argument("--partial", action="store_true")
    args = ap.parse_args(argv)
    if args.machine and args.partial:
        ap.error("--machine needs a whole profile; drop --partial")
    try:
        profile = load_json(args.profile)
        errors = check_profile(profile, args.partial)
        if args.machine and not errors:
            errors = check_machine(load_json(args.machine), profile)
        elif args.machine:
            errors.append("machine file: not checked until the profile is valid")
    except Unreadable as e:
        json.dump({"ok": False, "errors": [str(e)]}, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 2
    json.dump({"ok": not errors, "errors": errors}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
