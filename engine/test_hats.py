"""The hats: the manager's judgement, written down.

They hold no project's name or settings, name no AI tool, and name only engine
commands and profile settings that exist. The tool's own names live in the AI
tool driver's guide, which is held to the same commands.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import glob
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import context  # noqa: E402
import testkit as k  # noqa: E402
import zuuba  # noqa: E402
from test_boundaries import THEIRS  # noqa: E402

SKILL = os.path.join(k.ROOT, "hats", "zuuba")
HATS = sorted(glob.glob(os.path.join(SKILL, "*.md")))
GUIDES = sorted(glob.glob(os.path.join(k.ROOT, "drivers", "*", "guide.md")))
# What one AI tool calls the things the hats ask for in plain words.
TOOL_NAMES = re.compile(r"SendMessage|ScheduleWakeup|Cron(Create|List|Delete)|AskUserQuestion|PushNotification|"
                        r"ListAgents|Remote Control|\.claude|SKILL\.md", re.I)

with open(os.path.join(k.ROOT, "profile", "schema.json")) as fh:
    SCHEMA = json.load(fh)
SUBCOMMANDS = next(a for a in zuuba.parser()._actions if a.dest == "cmd").choices


def read(path):
    with open(path) as fh:
        return fh.read()


def spans(text):
    """Everything written in backticks, outside fenced blocks."""
    text = re.sub(r"(?s)```.*?```", "", text)
    return re.findall(r"`([^`\n]+)`", text)


def in_schema(dotted):
    node = SCHEMA
    for part in dotted.split("."):
        while "$ref" in node:
            node = SCHEMA["$defs"][node["$ref"].rsplit("/", 1)[-1]]
        if part in node.get("properties", {}):
            node = node["properties"][part]
        elif isinstance(node.get("items"), dict) and part in node["items"].get("properties", {}):
            node = node["items"]["properties"][part]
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


class Hats(unittest.TestCase):
    def test_the_skill_follows_the_open_format(self):
        text = read(os.path.join(SKILL, "SKILL.md"))
        fields = frontmatter(text)
        # The fields the open format defines; a tool's own extras would tie the skill to that tool.
        self.assertLessEqual(set(fields), {"name", "description", "license", "compatibility", "metadata", "allowed-tools"})
        self.assertEqual(fields["name"], os.path.basename(SKILL))
        self.assertRegex(fields["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertLessEqual(len(fields["name"]), 64)
        self.assertTrue(1 <= len(fields["description"]) <= 1024)
        self.assertLess(text.count("\n"), 500)

    def test_every_hat_the_manager_is_pointed_at_exists_and_none_is_orphaned(self):
        named = {s for s in spans(read(os.path.join(SKILL, "SKILL.md"))) if s.endswith(".md")}
        here = {os.path.basename(p) for p in HATS} - {"SKILL.md"}
        self.assertEqual(named, here)
        self.assertEqual(here, {"product-manager.md", "engineering-manager.md", "senior-engineer.md",
                                "release-manager.md", "on-call.md", "relay.md"})

    def test_the_hats_name_no_ai_tool_chat_channel_or_machine_type(self):
        for path in HATS:
            body = read(path) if not path.endswith("SKILL.md") else read(path).split("---\n", 2)[2]
            for n, line in enumerate(body.splitlines(), 1):
                for pattern in (THEIRS, TOOL_NAMES):
                    self.assertIsNone(pattern.search(line), "%s:%d names what only a driver's guide may: %s"
                                      % (os.path.basename(path), n, line.strip()))

    def test_the_hats_carry_no_time_of_day_and_no_address(self):
        # A time of day, a path on a machine or a web address is one project's fact.
        for path in HATS:
            for n, line in enumerate(read(path).splitlines(), 1):
                self.assertIsNone(re.search(r"\b\d{1,2}:\d{2}\b|https?://|(^|[\s`(])[~/][\w.-]+/", line),
                                  "%s:%d: %s" % (os.path.basename(path), n, line.strip()))

    def test_every_engine_command_named_exists_with_its_options(self):
        seen = set()
        for path in HATS + GUIDES:
            for span in spans(read(path)):
                words = span.split()
                if words[:1] != ["zuuba"] or len(words) < 2 or words[1].startswith(("<", "-")):
                    continue
                cmd, rest = words[1], words[2:]
                where = "%s: `%s`" % (os.path.basename(path), span)
                self.assertIn(cmd, SUBCOMMANDS, where)
                sub = SUBCOMMANDS[cmd]
                for word in rest:
                    if word.startswith("--"):
                        self.assertIn(word, sub._option_string_actions, where)
                # Words that must come from a fixed set (lease status, hold on dispatch, ...).
                plain = []
                for word in rest:
                    if word.startswith("-"):
                        break
                    plain.append(word)
                places = [a for a in sub._actions if not a.option_strings and a.dest != "help"]
                for word, place in zip(plain, places):
                    if place.choices and not word.startswith("<"):
                        self.assertIn(word, place.choices, where)
                seen.add(cmd)
        # The manager's whole working set is covered by the hats.
        self.assertLessEqual({"context", "profile", "clock", "load", "spawn", "resume", "stop", "pending", "usage",
                              "budget", "merge-batch", "check-pr", "power", "hold", "release", "watch", "lease",
                              "pair"}, seen)

    def test_every_profile_setting_named_exists_in_the_format(self):
        seen = set()
        for path in HATS:
            for span in spans(read(path)):
                if re.match(r"^[a-z_]+(\.[a-z_]+)+$", span) and not span.endswith(".md"):
                    self.assertTrue(in_schema(span), "%s names `%s`, which the profile format does not have"
                                    % (os.path.basename(path), span))
                    seen.add(span.split(".")[0])
        # Every section a hat of this step reads is read by name somewhere.
        self.assertLessEqual({"reach", "machines", "ai_tool", "code_home", "rulebooks", "routing", "release",
                              "monitoring", "domain", "marketing"}, seen)

    def test_every_key_of_an_engine_answer_named_is_one_the_engine_prints(self):
        source = "".join(read(p) for p in glob.glob(os.path.join(k.ENGINE, "*.py")) if "test" not in os.path.basename(p))
        # What a session is asking comes through the AI tool driver, in the words every driver must use.
        source += "".join(read(p) for p in glob.glob(os.path.join(k.ROOT, "drivers", "*", "driver.py")))
        source += json.dumps(SCHEMA)
        for path in HATS + GUIDES:
            for span in spans(read(path)):
                if re.match(r"^[a-z]+(_[a-z]+)+$", span):
                    printed = '"%s"' % span in source or re.search(r"\b%s=" % span, source)
                    self.assertTrue(printed, "%s names `%s`, which the engine never prints"
                                    % (os.path.basename(path), span))

    def test_the_guide_the_engine_points_the_manager_at_exists_for_every_ai_tool(self):
        offered = SCHEMA["properties"]["ai_tool"]["properties"]["driver"]["enum"]
        self.assertEqual(sorted(os.path.basename(os.path.dirname(p)) for p in GUIDES), sorted(offered))
        for name in offered:
            driver = context.load_driver(name, "ai_tool")
            # The prompts the driver starts the manager and the relay with are modes the skill has.
            for role in ("manager", "relay"):
                self.assertIn(driver.playbook_prompt(role), read(os.path.join(SKILL, "SKILL.md")))


if __name__ == "__main__":
    unittest.main()
