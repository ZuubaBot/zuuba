"""The hats: the manager's judgement, written down.

They hold no project's name or settings, name no AI tool, and name only engine
commands and profile settings that exist. The tool's own names live in the AI
tool driver's guide, which is held to the same commands.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import glob
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import context  # noqa: E402
import testkit as k  # noqa: E402
import testkit_prose as prose  # noqa: E402
from testkit_prose import SCHEMA, read, spans  # noqa: E402

SKILL = os.path.join(k.ROOT, "hats", "zuuba")
HATS = sorted(glob.glob(os.path.join(SKILL, "*.md")))
GUIDES = sorted(glob.glob(os.path.join(k.ROOT, "drivers", "*", "guide.md")))


class Hats(unittest.TestCase):
    def test_the_skill_follows_the_open_format(self):
        prose.check_skill_format(self, SKILL)

    def test_every_hat_the_manager_is_pointed_at_exists_and_none_is_orphaned(self):
        named = {s for s in spans(read(os.path.join(SKILL, "SKILL.md"))) if s.endswith(".md")}
        here = {os.path.basename(p) for p in HATS} - {"SKILL.md"}
        self.assertEqual(named, here)
        self.assertEqual(here, {"product-manager.md", "engineering-manager.md", "senior-engineer.md",
                                "release-manager.md", "on-call.md", "cost-controller.md", "data-analyst.md",
                                "architect.md", "health-ladder.md"})

    def test_the_hats_name_no_ai_tool_chat_channel_or_machine_type(self):
        prose.check_plain_words(self, HATS)

    def test_the_hats_carry_no_time_of_day_and_no_address(self):
        prose.check_no_project_facts(self, HATS)

    def test_every_engine_command_named_exists_with_its_options(self):
        seen = prose.check_commands(self, HATS + GUIDES)
        # The manager's whole working set is covered by the hats.
        self.assertLessEqual({"context", "profile", "clock", "load", "spawn", "resume", "stop", "pending", "usage",
                              "budget", "merge-batch", "check-pr", "power", "hold", "release", "watch", "lease",
                              "pair", "stages"}, seen)
        # Chat commands in SKILL.md cover `stages` directly (not only via engineering-manager.md).
        self.assertIn("stages", prose.check_commands(self, [os.path.join(SKILL, "SKILL.md")]))

    def test_every_profile_setting_named_exists_in_the_format(self):
        seen = prose.check_settings(self, HATS)
        # Every section a hat of this step reads is read by name somewhere.
        self.assertLessEqual({"reach", "machines", "ai_tool", "code_home", "rulebooks", "routing", "release",
                              "monitoring", "domain", "marketing"}, seen)

    def test_every_key_of_an_engine_answer_named_is_one_the_engine_prints(self):
        prose.check_keys(self, HATS + GUIDES)

    def test_every_rulebook_section_pointed_at_exists(self):
        prose.check_rulebook_sections(self, HATS)

    def test_the_guide_the_engine_points_the_manager_at_exists_for_every_ai_tool(self):
        offered = SCHEMA["properties"]["ai_tool"]["properties"]["driver"]["enum"]
        self.assertEqual(sorted(os.path.basename(os.path.dirname(p)) for p in GUIDES), sorted(offered))
        for name in offered:
            driver = context.load_driver(name, "ai_tool")
            # The prompts the driver starts the manager and the relay with are modes the skill has
            # (the relay's says it is retired, so a leftover one ends).
            for role in ("manager", "relay"):
                self.assertIn(driver.playbook_prompt(role), read(os.path.join(SKILL, "SKILL.md")))


if __name__ == "__main__":
    unittest.main()
