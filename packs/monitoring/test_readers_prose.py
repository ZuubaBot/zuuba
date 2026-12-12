"""The readers' pages and scripts, held to the rules every reader keeps.

A reader may name its own tool, and nothing else that the rest of Zuuba may
not: no project's facts, no AI tool, and only engine commands, profile settings
and keys that exist. Its script only reads, takes no secret as an argument,
uses the standard library alone, and returns every field the triage playbook's
page on readers lists.

  python3 -m unittest discover -s packs/monitoring -p 'test_*.py'
"""

import ast
import glob
import os
import re
import sys
import unittest

PACK = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(PACK))
sys.path[:0] = [PACK, os.path.join(ROOT, "engine")]
import readerkit as kit  # noqa: E402
import testkit_prose as prose  # noqa: E402

READERS = sorted(os.path.dirname(p) for p in glob.glob(os.path.join(PACK, "*", "SKILL.md")))
PAGES = [os.path.join(r, "SKILL.md") for r in READERS] + [os.path.join(PACK, "README.md")]
SCRIPTS = sorted(glob.glob(os.path.join(PACK, "read-*", "*.py")))
ERROR_READERS = ("read-cloudwatch", "read-sentry")
STANDARD = set(getattr(sys, "stdlib_module_names", ())) or {
    "argparse", "concurrent", "datetime", "decimal", "json", "os", "re", "stat", "statistics", "subprocess", "sys", "time",
    "urllib", "zoneinfo"}


def source(path):
    with open(path) as fh:
        return fh.read()


class Pages(unittest.TestCase):
    def test_every_reader_is_a_skill_named_read_and_its_tool_with_a_script_beside_it(self):
        self.assertEqual([os.path.basename(r) for r in READERS], ["read-aws-bill", "read-cloudwatch", "read-posthog", "read-sentry"])
        for reader in READERS:
            prose.check_skill_format(self, reader)
            self.assertTrue(os.path.basename(reader).startswith("read-"))
            scripts = glob.glob(os.path.join(reader, "*.py"))
            self.assertEqual(len(scripts), 1, reader)
            self.assertIn("`%s`" % os.path.basename(scripts[0]), source(os.path.join(reader, "SKILL.md")))
        # A folder in the pack is a reader: none without its page.
        folders = [p for p in glob.glob(os.path.join(PACK, "*")) if os.path.isdir(p) and os.path.basename(p) != "__pycache__"]
        self.assertEqual(sorted(folders), READERS)

    def test_they_hold_no_projects_facts(self):
        prose.check_no_project_facts(self, PAGES)

    def test_they_name_their_own_tool_and_no_ai_tool_chat_channel_or_machine_type(self):
        prose.check_plain_words(self, PAGES)

    def test_every_engine_command_named_exists(self):
        prose.check_commands(self, PAGES)

    def test_every_profile_setting_named_exists_in_the_format(self):
        seen = prose.check_settings(self, PAGES)
        self.assertLessEqual({"monitoring", "cloud", "reach"}, seen)

    def test_every_key_of_an_engine_answer_named_is_one_something_prints(self):
        prose.check_keys(self, PAGES)

    def test_every_page_says_what_a_reader_must(self):
        for reader in READERS:
            text = source(os.path.join(reader, "SKILL.md"))
            for must in ("**You only read.**", "## Rules this reader keeps", "cannot tell you", "## When it is refused", "## Access",
                         "Nothing here has been run against a real account.", "**Confirmed there:**", "ot in the documentation", "**Exit 0**"):
                self.assertTrue(must in text, "%s lacks: %s" % (os.path.basename(reader), must))
            # The day its tool's documentation was read.
            self.assertRegex(text, r"Read on \d{4}-\d{2}-\d{2}", reader)

    def test_the_pack_page_lists_every_reader_every_key_and_every_fault(self):
        readme = source(os.path.join(PACK, "README.md"))
        for reader in READERS:
            self.assertIn("`%s`" % os.path.basename(reader), readme)
        for key in kit.answer("r", "x"):
            self.assertIn("`%s`" % key, readme, "the form's key %s is not on the pack's page" % key)
        raised = set()
        for path in SCRIPTS + [os.path.join(PACK, "readerkit.py")]:
            raised |= set(re.findall(r'Stop\(\s*"([a-z-]+)"', source(path)))
            raised |= set(re.findall(r'"fault":\s*"([a-z-]+)"', source(path)))
            raised |= set(re.findall(r'\bfault="([a-z-]+)"', source(path)))
        listed = set(re.findall(r"`([a-z]+(?:-[a-z]+)*)`", readme.split("`fault` is one of:")[1].split("\n")[0]))
        self.assertEqual(raised, listed)


class Scripts(unittest.TestCase):
    def test_they_use_the_standard_library_and_the_kit_alone(self):
        for path in SCRIPTS + [os.path.join(PACK, "readerkit.py")]:
            for node in ast.walk(ast.parse(source(path))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module] if isinstance(node, ast.ImportFrom) else []
                for name in names:
                    self.assertIn(name.split(".")[0], STANDARD | {"readerkit"}, "%s imports %s" % (os.path.basename(path), name))

    def test_no_script_takes_a_secret_as_an_argument_or_writes_a_file(self):
        for path in SCRIPTS + [os.path.join(PACK, "readerkit.py")]:
            text = source(path)
            for option in re.findall(r'add_argument\("(--[a-z-]+)"', text):
                self.assertNotRegex(option, r"token|key|secret|password", "%s takes %s" % (os.path.basename(path), option))
            self.assertNotRegex(text, r"open\([^)]*[\"'][wax]\+?b?[\"']", os.path.basename(path))
            self.assertNotRegex(text, r"\.write_text\(|os\.remove|shutil|os\.unlink", os.path.basename(path))

    def test_what_the_client_is_asked_never_changes_anything(self):
        """Every command given to Amazon's client is one that reads, or that
        starts and stops the reader's own query."""
        allowed = {("sts", "get-caller-identity"), ("logs", "describe-log-groups"), ("logs", "start-query"),
                   ("logs", "get-query-results"), ("logs", "stop-query"), ("cloudwatch", "get-metric-statistics"),
                   ("ce", "get-cost-and-usage"), ("ce", "get-cost-forecast"), ("billing", "get-credits"),
                   ("freetier", "get-account-plan-state"), ("freetier", "get-free-tier-usage")}
        for path in SCRIPTS + [os.path.join(PACK, "readerkit.py")]:
            for service, command in re.findall(r'(?:run|must)\("([a-z]+)", "([a-z-]+)"', source(path)):
                self.assertIn((service, command), allowed, os.path.basename(path))
        # Over HTTP: the error reader only ever sends GET, and the usage reader only its one query.
        self.assertNotIn("body", source(os.path.join(PACK, "read-sentry", "sentry.py")).split("def get")[1].split("def pages")[0])
        self.assertEqual(source(os.path.join(PACK, "read-posthog", "posthog.py")).count("kit.fetch("), 1)

    def test_an_error_reader_returns_every_field_of_a_row(self):
        page = source(os.path.join(ROOT, "playbooks", "log-triage", "readers.md"))
        block = page.split("A row of the error read:")[1].split("```")[1]
        fields = [line.split()[0] for line in block.strip().splitlines()]
        self.assertEqual(len(fields), 13, fields)
        for reader in ERROR_READERS:
            script = glob.glob(os.path.join(PACK, reader, "*.py"))[0]
            for field in fields:
                self.assertIn('"%s":' % field, source(script), "%s returns no %s" % (reader, field))

    def test_an_error_reader_answers_every_read_asked_of_an_error_source(self):
        for reader in ERROR_READERS:
            script = source(glob.glob(os.path.join(PACK, reader, "*.py"))[0])
            self.assertIn('choices=["proof", "errors", "failures", "history"]', script, reader)


if __name__ == "__main__":
    unittest.main()
