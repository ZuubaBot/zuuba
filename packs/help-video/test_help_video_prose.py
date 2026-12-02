"""The help-video pack's pages, held to the rules every playbook keeps.

A pack may name the outside tools of its own stack, and nothing else the rest
of Zuuba may not: no project's facts, no AI tool, and only engine commands,
profile settings and keys that exist.

  python3 -m unittest discover -s packs/help-video -p 'test_*.py'
"""

import glob
import os
import sys
import unittest

PACK = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(PACK))
sys.path.insert(0, os.path.join(ROOT, "engine"))
import testkit_prose as prose  # noqa: E402

RECORDERS = sorted(os.path.dirname(p) for p in glob.glob(os.path.join(PACK, "*", "SKILL.md")))
PAGES = sorted(glob.glob(os.path.join(PACK, "**", "*.md"), recursive=True))


class Pages(unittest.TestCase):
    def test_every_folder_is_a_recorder_in_the_open_skill_format(self):
        self.assertEqual([os.path.basename(r) for r in RECORDERS], ["record-help-video"])
        for folder in RECORDERS:
            prose.check_skill_format(self, folder)
        folders = [p for p in glob.glob(os.path.join(PACK, "*")) if os.path.isdir(p) and os.path.basename(p) != "__pycache__"]
        self.assertEqual(sorted(folders), RECORDERS)

    def test_they_hold_no_projects_facts(self):
        prose.check_no_project_facts(self, PAGES)

    def test_they_name_no_ai_tool_chat_channel_or_machine_type(self):
        prose.check_plain_words(self, PAGES)

    def test_every_engine_command_named_exists(self):
        prose.check_commands(self, PAGES)

    def test_every_profile_setting_named_exists_in_the_format(self):
        prose.check_settings(self, PAGES)

    def test_every_key_of_an_engine_answer_named_is_one_something_prints(self):
        prose.check_keys(self, PAGES)

    def test_every_rulebook_section_pointed_at_exists(self):
        prose.check_rulebook_sections(self, PAGES)

    def test_the_playbook_it_serves_is_shipped(self):
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "playbooks", "help-video", "SKILL.md")))


if __name__ == "__main__":
    unittest.main()
