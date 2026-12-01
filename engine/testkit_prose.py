"""testkit_prose: the checks every piece of written judgement is held to.

Hats, playbooks, rulebooks and a tool's guide are prose that a model acts on.
A wrong name in one becomes a wrong action, so each name is checked against
what exists: the engine's commands and options, the profile's settings, the
keys the engine prints, the rulebooks' sections.
"""

import glob
import json
import os
import re

import testkit as k
import zuuba
from test_boundaries import THEIRS

# What one AI tool calls the things prose asks for in plain words.
TOOL_NAMES = re.compile(r"SendMessage|ScheduleWakeup|Cron(Create|List|Delete)|AskUserQuestion|PushNotification|"
                        r"ListAgents|Remote Control|EnterWorktree|ExitWorktree|\.claude\b|CLAUDE\.md", re.I)
# A time of day, a path on one machine or a web address is one project's fact.
PROJECT_FACTS = re.compile(r"\b\d{1,2}:\d{2}\b|https?://|(^|[\s`(])[~/][\w.-]+/")

with open(os.path.join(k.ROOT, "profile", "schema.json")) as fh:
    SCHEMA = json.load(fh)
SUBCOMMANDS = next(a for a in zuuba.parser()._actions if a.dest == "cmd").choices
# Commands the guards will add (playbooks/README.md, "Where each rule lives"),
# with the first word each takes. Prose may name them before they are built;
# once one exists in the engine, the engine's own definition is used.
PROMISED = {"checks": ("before-review", "merge", "release"),
            "review": ("size", "needs", "record", "check"),
            "worktrees": ("clean",)}
ENGINE_SOURCE = None


def read(path):
    with open(path) as fh:
        return fh.read()


def body(path):
    """A file's text, without the frontmatter a skill starts with."""
    text = read(path)
    return text.split("---\n", 2)[2] if text.startswith("---\n") else text


def spans(text):
    """Everything written in backticks, outside fenced blocks."""
    text = re.sub(r"(?s)```.*?```", "", text)
    return re.findall(r"`([^`\n]+)`", text)


def _whole(node):
    """A node with its reference followed."""
    while "$ref" in node:
        node = SCHEMA["$defs"][node["$ref"].rsplit("/", 1)[-1]]
    return node


def in_schema(dotted):
    node = SCHEMA
    for part in dotted.split("."):
        node = _whole(node)
        if part in node.get("properties", {}):
            node = node["properties"][part]
            continue
        # A setting of each entry in a list is named through the list.
        item = _whole(node["items"]) if isinstance(node.get("items"), dict) else {}
        if part in item.get("properties", {}):
            node = item["properties"][part]
        else:
            return False
    return True


def frontmatter(text):
    m = re.match(r"(?s)---\n(.*?)\n---\n", text)
    fields = {}
    for line in (m.group(1) if m else "").splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


def name_of(path):
    return os.path.relpath(path, k.ROOT)


def check_skill_format(case, folder):
    """The open skill format: the fields it defines and no tool's extras."""
    text = read(os.path.join(folder, "SKILL.md"))
    fields = frontmatter(text)
    where = name_of(folder)
    case.assertLessEqual(set(fields), {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}, where)
    case.assertEqual(fields.get("name"), os.path.basename(folder), where)
    case.assertRegex(fields["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$", where)
    case.assertLessEqual(len(fields["name"]), 64, where)
    case.assertTrue(1 <= len(fields.get("description", "")) <= 1024, "%s: a description of 1 to 1024 characters" % where)
    case.assertLess(text.count("\n"), 500, where)


def check_plain_words(case, paths):
    """No AI tool, chat channel or kind of machine by name."""
    for path in paths:
        for n, line in enumerate(body(path).splitlines(), 1):
            for pattern in (THEIRS, TOOL_NAMES):
                case.assertIsNone(pattern.search(line), "%s:%d names what only a driver's guide may: %s"
                                  % (name_of(path), n, line.strip()))


def check_no_project_facts(case, paths):
    for path in paths:
        for n, line in enumerate(body(path).splitlines(), 1):
            case.assertIsNone(PROJECT_FACTS.search(line), "%s:%d holds what looks like one project's fact: %s"
                              % (name_of(path), n, line.strip()))


def check_commands(case, paths):
    """Every `zuuba <command>` exists, with its options and fixed words.
    Returns the commands seen."""
    seen = set()
    for path in paths:
        for span in spans(read(path)):
            words = span.split()
            if words[:1] != ["zuuba"] or len(words) < 2 or words[1].startswith(("<", "-", ".")):
                continue
            cmd, rest = words[1], words[2:]
            where = "%s: `%s`" % (name_of(path), span)
            seen.add(cmd)
            if cmd not in SUBCOMMANDS and cmd in PROMISED:
                if rest and not rest[0].startswith(("<", "-")):
                    case.assertIn(rest[0], PROMISED[cmd], where)
                continue
            case.assertIn(cmd, SUBCOMMANDS, where)
            sub = SUBCOMMANDS[cmd]
            for word in rest:
                if word.startswith("--"):
                    case.assertIn(word, sub._option_string_actions, where)
            # Words that must come from a fixed set (lease status, hold on dispatch, ...).
            plain = []
            for word in rest:
                if word.startswith("-"):
                    break
                plain.append(word)
            places = [a for a in sub._actions if not a.option_strings and a.dest != "help"]
            for word, place in zip(plain, places):
                if place.choices and not word.startswith("<"):
                    case.assertIn(word, place.choices, where)
    return seen


def check_settings(case, paths):
    """Every profile setting named exists. Returns the sections seen."""
    seen = set()
    for path in paths:
        for span in spans(read(path)):
            if re.match(r"^[a-z_]+(\.[a-z_]+)+$", span) and not span.endswith((".md", ".py", ".json", ".sh")):
                case.assertTrue(in_schema(span), "%s names `%s`, which the profile format does not have"
                                % (name_of(path), span))
                seen.add(span.split(".")[0])
    return seen


def check_keys(case, paths):
    """Every key of an engine answer named is one the engine (or a driver) prints."""
    global ENGINE_SOURCE
    if ENGINE_SOURCE is None:
        files = [p for p in glob.glob(os.path.join(k.ENGINE, "*.py")) if "test" not in os.path.basename(p)]
        files += glob.glob(os.path.join(k.ROOT, "drivers", "*", "driver.py"))
        files += glob.glob(os.path.join(k.ROOT, "guards", "*.py"))
        ENGINE_SOURCE = "".join(read(p) for p in files) + json.dumps(SCHEMA)
    for path in paths:
        for span in spans(read(path)):
            if re.match(r"^[a-z]+(_[a-z]+)+$", span):
                printed = '"%s"' % span in ENGINE_SOURCE or re.search(r"\b%s=" % span, ENGINE_SOURCE)
                case.assertTrue(printed, "%s names `%s`, which nothing prints" % (name_of(path), span))


def headings(path):
    return {m.group(1).strip() for m in re.finditer(r"(?m)^#{1,6}\s+(.+?)\s*$", read(path))}


def check_rulebook_sections(case, paths):
    """`the workflow rulebook, "Title"` must name a section that rulebook has."""
    for path in paths:
        for book, title in re.findall(r"(?i)the (workflow|testing) rulebook, \"([^\"]+)\"", read(path)):
            rulebook = os.path.join(k.ROOT, "rulebooks", book.lower() + ".md")
            if not os.path.isfile(rulebook):
                continue   # not written yet
            case.assertIn(title, headings(rulebook), "%s points at a section the %s rulebook does not have: %s"
                          % (name_of(path), book, title))
