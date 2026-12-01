"""The release half of the go-live pack: its playbook's prose, and its tools.

A pack may name the one stack it supports, so its pages are not held to the
rule against naming outside services. They are held to everything else a
playbook is: the open skill format, no project's facts, no AI tool by name,
and only engine commands, profile settings and rulebook sections that exist.

The pack's tools carry their own tests beside them, against stand-ins. They
are loaded here so that the one command that checks the engine checks them too.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import glob
import importlib
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as k  # noqa: E402
import testkit_prose as prose  # noqa: E402

PACK = os.path.join(k.ROOT, "packs", "go-live")
PLAYBOOK = os.path.join(PACK, "mobile", "mobile-release")
PAGES = sorted(glob.glob(os.path.join(PLAYBOOK, "*.md")))
READMES = [os.path.join(PACK, "release", "README.md"), os.path.join(PACK, "mobile", "README.md")]
TOOL_TESTS = (("release", "test_release"), ("mobile", "test_mobile"))


class GoLiveRelease(unittest.TestCase):
    def test_the_mobile_release_playbook_follows_the_open_format(self):
        prose.check_skill_format(self, PLAYBOOK)
        self.assertEqual(len(PAGES), 3)

    def test_the_pages_hold_no_projects_facts(self):
        prose.check_no_project_facts(self, PAGES + READMES)

    def test_the_pages_name_no_ai_tool(self):
        for path in PAGES + READMES:
            for n, line in enumerate(prose.body(path).splitlines(), 1):
                self.assertIsNone(prose.TOOL_NAMES.search(line), "%s:%d names an AI tool's own word: %s"
                                  % (prose.name_of(path), n, line.strip()))

    def test_every_engine_command_named_exists_with_its_options(self):
        prose.check_commands(self, PAGES + READMES)

    def test_every_profile_setting_named_exists_in_the_format(self):
        seen = prose.check_settings(self, PAGES + READMES)
        self.assertLessEqual({"release", "routing"}, seen)

    def test_every_key_of_an_engine_answer_named_is_one_something_prints(self):
        prose.check_keys(self, PAGES)

    def test_every_rulebook_section_pointed_at_exists(self):
        prose.check_rulebook_sections(self, PAGES + READMES)

    def test_every_page_and_tool_the_pages_point_at_is_there(self):
        for path in PAGES + READMES:
            for span in prose.spans(prose.read(path)):
                name = span.split()[0].split("/")[-1]
                if name.endswith((".py", ".md", ".yml", ".json")) and not span.startswith((".", "docs/", "packs/", "playbooks/")):
                    found = glob.glob(os.path.join(PACK, "**", name), recursive=True)
                    self.assertTrue(found, "%s points at %s, which is not in the pack" % (prose.name_of(path), span))


def load_tests(loader, tests, _pattern):
    """The tools' own tests ride along with the engine's."""
    for folder, module in TOOL_TESTS:
        sys.path.insert(0, os.path.join(PACK, folder))
        tests.addTests(loader.loadTestsFromModule(importlib.import_module(module)))
    return tests


if __name__ == "__main__":
    unittest.main()
