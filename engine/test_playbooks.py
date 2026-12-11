"""Playbooks and rulebooks: what workers follow.

Held to the rules in playbooks/README.md: no AI tool by name, no project's
facts, and only names that exist.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import glob
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as k  # noqa: E402
import testkit_prose as prose  # noqa: E402

PLAYBOOKS = sorted(os.path.dirname(p) for p in glob.glob(os.path.join(k.ROOT, "playbooks", "*", "SKILL.md")))
PAGES = sorted(glob.glob(os.path.join(k.ROOT, "playbooks", "*", "**", "*.md"), recursive=True))
RULEBOOKS = sorted(glob.glob(os.path.join(k.ROOT, "rulebooks", "*.md")))
RULEBOOKS = [p for p in RULEBOOKS if os.path.basename(p) != "README.md"]


class Playbooks(unittest.TestCase):
    def test_every_playbook_follows_the_open_format(self):
        for folder in PLAYBOOKS:
            prose.check_skill_format(self, folder)
        # A folder under playbooks/ is a playbook: none without its SKILL.md.
        folders = [p for p in glob.glob(os.path.join(k.ROOT, "playbooks", "*")) if os.path.isdir(p)]
        self.assertEqual(sorted(folders), PLAYBOOKS)

    def test_they_name_no_ai_tool_chat_channel_or_machine_type(self):
        prose.check_plain_words(self, PAGES + RULEBOOKS)

    def test_they_hold_no_projects_facts(self):
        prose.check_no_project_facts(self, PAGES + RULEBOOKS)

    def test_every_engine_command_named_exists_with_its_options(self):
        prose.check_commands(self, PAGES + RULEBOOKS)

    def test_every_profile_setting_named_exists_in_the_format(self):
        prose.check_settings(self, PAGES + RULEBOOKS)

    def test_every_key_of_an_engine_answer_named_is_one_something_prints(self):
        prose.check_keys(self, PAGES + RULEBOOKS)

    def test_every_rulebook_section_pointed_at_exists(self):
        prose.check_rulebook_sections(self, PAGES + RULEBOOKS)

    def test_every_building_playbook_points_at_staged_mode(self):
        # Listed by hand on purpose (rulebooks/testing.md): every playbook that builds a change.
        expected = (
            "ship", "spec-to-ship", "prod-bug-loop", "qa", "help-video",
            "stored-data-change", "merge-local-changes", "build", "refresh-tools",
        )
        for name in expected:
            with self.subTest(playbook=name):
                path = os.path.join(k.ROOT, "playbooks", name, "SKILL.md")
                self.assertTrue(os.path.isfile(path), "missing playbook: %s" % name)
                self.assertIsNotNone(
                    re.search(r'[Tt]he workflow rulebook, "Staged mode"', prose.read(path)),
                    "%s does not point at the workflow rulebook's Staged mode section" % name,
                )

    def test_the_onboarding_page_an_ai_is_handed_names_only_what_exists(self):
        page = os.path.join(k.ROOT, "ONBOARDING.md")
        prose.check_plain_words(self, [page])          # it is for any AI tool, so it names none
        seen = prose.check_commands(self, [page])
        prose.check_settings(self, [page])
        prose.check_keys(self, [page])
        self.assertLessEqual({"up", "setup", "health"}, seen)
        # It sends the AI to the setup playbook, which must be there.
        self.assertTrue(os.path.isfile(os.path.join(k.ROOT, "playbooks", "setup", "SKILL.md")))
        with open(os.path.join(k.ROOT, "README.md")) as fh:
            self.assertIn("ONBOARDING.md", fh.read())

    def test_every_playbook_the_default_profile_routes_to_is_shipped(self):
        if not PLAYBOOKS:
            self.skipTest("no playbooks yet")
        import json
        with open(os.path.join(k.ROOT, "profile", "defaults.json")) as fh:
            routing = json.load(fh)["routing"]
        shipped = {os.path.basename(p) for p in PLAYBOOKS}
        for kind, name in list(routing["orders"].items()) + list(routing["procedures"].items()):
            self.assertIn(name, shipped, "the default for %s is %s, which is not in playbooks/" % (kind, name))


if __name__ == "__main__":
    unittest.main()
