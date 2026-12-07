"""Tests for guide_check.py: every rule it holds a page and a change to.

    python3 -m unittest discover -s playbooks/user-guide -p 'test_*.py'

Each test builds a throwaway git repository with a main branch and a change
on a branch of its own, the way a worker's worktree stands before it reports
its change ready.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guide_check as gc  # noqa: E402

PAGE = """---
id: {id}
title: {title}
watch: {watch}
---

Say what the job is in a sentence.

## Step 1: Open the screen
Tap **Settings**.
"""


class Repo:
    def __init__(self):
        self.root = tempfile.mkdtemp(prefix="guide-check-")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "test@localhost")
        self.git("config", "user.name", "Test")
        self.git("config", "commit.gpgsign", "false")

    def git(self, *args):
        subprocess.run(["git", "-C", self.root] + list(args), check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def write(self, path, text):
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as fh:
            fh.write(text)

    def page(self, path, page_id="set-up", title="Set it up", watch='["app/settings/**"]'):
        self.write(path, PAGE.format(id=page_id, title=title, watch=watch))

    def commit(self, message="change"):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def branch(self):
        self.git("checkout", "-q", "-b", "feature/x")

    def run(self, base="main", videos=None):
        argv = ["--pages", "docs/guide", "--repo", self.root]
        if base:
            argv += ["--base", base]
        if videos:
            argv += ["--videos", videos]
        out = io.StringIO()
        with redirect_stdout(out):
            code = gc.main(argv)
        return code, json.loads(out.getvalue())

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


class GuideCheck(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.close)
        self.repo.write("app/settings/screen.txt", "one\n")
        self.repo.write("app/other/screen.txt", "one\n")
        self.repo.write("docs/guide/README.md", "# How the guide is written\n")
        self.repo.page("docs/guide/owner/set-up.md")
        self.repo.commit("start")
        self.repo.branch()

    # ------------------------------------------------------------ a sound guide

    def test_a_clean_change_passes(self):
        code, answer = self.repo.run()
        self.assertEqual(code, 0, answer)
        self.assertEqual(answer["pages"], 1)          # the README has no front matter: not a page
        self.assertEqual(answer["touched"], [])

    def test_an_unrelated_change_passes(self):
        self.repo.write("app/other/screen.txt", "two\n")
        self.repo.commit()
        code, answer = self.repo.run()
        self.assertEqual((code, answer["touched"]), (0, []))

    # ------------------------------------------------------------ pages

    def test_a_page_without_an_id_is_a_problem(self):
        self.repo.write("docs/guide/owner/bad.md", "---\ntitle: No id\n---\nText.\n")
        code, answer = self.repo.run(base=None)
        self.assertEqual(code, 3)
        self.assertIn("needs an id", answer["problems"][0])

    def test_an_id_that_is_not_lowercase_with_dashes_is_a_problem(self):
        self.repo.page("docs/guide/owner/bad.md", page_id="Set_Up2")
        code, answer = self.repo.run(base=None)
        self.assertEqual(code, 3)

    def test_a_page_without_a_title_is_a_problem(self):
        self.repo.write("docs/guide/owner/bad.md", "---\nid: no-title\n---\nText.\n")
        code, answer = self.repo.run(base=None)
        self.assertEqual(code, 3)
        self.assertIn("needs a title", answer["problems"][0])

    def test_two_pages_with_one_id_is_a_problem(self):
        self.repo.page("docs/guide/staff/set-up.md")
        self.repo.commit()
        code, answer = self.repo.run(base=None)
        self.assertEqual(code, 3)
        self.assertIn("also used by", answer["problems"][0])

    def test_a_watch_pattern_that_matches_nothing_is_a_problem(self):
        self.repo.page("docs/guide/owner/gone.md", page_id="gone", watch='["app/removed/*.txt"]')
        self.repo.commit()
        code, answer = self.repo.run(base=None)
        self.assertEqual(code, 3)
        self.assertIn("matches no tracked file", answer["problems"][0])

    def test_a_watch_pattern_that_matches_only_an_untracked_file_is_a_problem(self):
        self.repo.write("app/new/screen.txt", "not added\n")
        self.repo.page("docs/guide/owner/new.md", page_id="new", watch='["app/new/*"]')
        code, answer = self.repo.run(base=None)
        self.assertEqual(code, 3)

    def test_a_watch_list_may_be_written_as_lines(self):
        self.repo.write("docs/guide/owner/lines.md",
                        "---\nid: lines\ntitle: Lines\nwatch:\n  - app/other/*.txt\n  - \"app/settings/**\"\n---\nText.\n")
        self.repo.commit()
        self.repo.write("app/other/screen.txt", "two\n")
        self.repo.commit()
        code, answer = self.repo.run()
        self.assertEqual([t["page"] for t in answer["touched"]], ["lines"])

    def test_a_quoted_item_may_hold_a_comma(self):
        self.assertEqual(gc._inline_list('[a, "b, c", \'d\']'), ["a", "b, c", "d"])

    def test_an_empty_item_in_a_list_is_a_problem(self):
        with self.assertRaises(ValueError):
            gc._inline_list("[a, ]")

    def test_a_list_that_is_not_closed_is_a_problem(self):
        self.repo.write("docs/guide/owner/open.md", "---\nid: open\ntitle: Open\nwatch: [app/other/*\n---\nText.\n")
        code, answer = self.repo.run(base=None)
        self.assertEqual(code, 3)
        self.assertIn("cannot be read", answer["problems"][0])

    # ------------------------------------------------------------ patterns

    def test_patterns_are_gits(self):
        self.assertTrue(gc.pattern_to_regex("app/**").match("app/a/b/c.txt"))
        self.assertTrue(gc.pattern_to_regex("app/**/c.txt").match("app/c.txt"))
        self.assertFalse(gc.pattern_to_regex("app/*.txt").match("app/a/c.txt"))
        self.assertTrue(gc.pattern_to_regex("app/?.txt").match("app/c.txt"))
        self.assertFalse(gc.pattern_to_regex("app/c.txt").match("app/cxtxt"))

    # ------------------------------------------------------------ a change

    def test_a_watched_file_changed_without_its_page_is_stale(self):
        self.repo.write("app/settings/screen.txt", "two\n")
        self.repo.commit()
        code, answer = self.repo.run()
        self.assertEqual(code, 3)
        self.assertEqual(answer["stale"], ["set-up"])
        self.assertEqual(answer["touched"][0]["files"], ["app/settings/screen.txt"])

    def test_updating_the_page_in_the_same_change_passes(self):
        self.repo.write("app/settings/screen.txt", "two\n")
        self.repo.page("docs/guide/owner/set-up.md", title="Set it up again")
        self.repo.commit()
        code, answer = self.repo.run()
        self.assertEqual(code, 0, answer)
        self.assertEqual(answer["touched"][0]["state"], "updated")

    def test_a_trailer_with_a_reason_excuses_the_page(self):
        self.repo.write("app/settings/screen.txt", "two\n")
        self.repo.commit("refactor(settings): split the screen\n\nGuide-Unchanged: set-up -- nothing a user sees moved")
        code, answer = self.repo.run()
        self.assertEqual(code, 0, answer)
        self.assertEqual(answer["touched"][0]["state"], "excused")
        self.assertEqual(answer["touched"][0]["reason"], "nothing a user sees moved")

    def test_a_trailer_for_another_page_does_not_count(self):
        self.repo.write("app/settings/screen.txt", "two\n")
        self.repo.commit("refactor: x\n\nGuide-Unchanged: some-other-page -- not this one")
        code, answer = self.repo.run()
        self.assertEqual(code, 3)

    def test_a_trailer_without_a_reason_does_not_count(self):
        self.repo.write("app/settings/screen.txt", "two\n")
        self.repo.commit("refactor: x\n\nGuide-Unchanged: set-up -- ")
        code, answer = self.repo.run()
        self.assertEqual(code, 3)

    def test_editing_the_guide_itself_touches_no_page(self):
        self.repo.page("docs/guide/owner/all.md", page_id="all", title="All", watch='["docs/**"]')
        self.repo.commit()
        self.repo.page("docs/guide/owner/set-up.md", title="Set it up again")
        self.repo.commit()
        code, answer = self.repo.run()
        self.assertEqual((code, answer["touched"]), (0, []))

    def test_an_uncommitted_change_counts(self):
        self.repo.write("app/settings/screen.txt", "two\n")
        code, answer = self.repo.run()
        self.assertEqual(answer["stale"], ["set-up"])

    def test_a_change_on_the_main_branch_after_the_branch_left_it_is_not_the_changes(self):
        self.repo.git("checkout", "-q", "main")
        self.repo.write("app/settings/screen.txt", "main moved\n")
        self.repo.commit()
        self.repo.git("checkout", "-q", "feature/x")
        code, answer = self.repo.run()
        self.assertEqual((code, answer["touched"]), (0, []))

    def test_a_base_that_is_not_here_cannot_be_told(self):
        code, answer = self.repo.run(base="no-such-branch")
        self.assertEqual(code, 1)
        self.assertIn("no common point", answer["error"])

    def test_a_folder_that_is_not_there_cannot_be_told(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = gc.main(["--pages", "docs/nothing", "--repo", self.repo.root])
        self.assertEqual(code, 1)

    def test_a_missing_argument_is_asked_wrongly(self):
        with redirect_stdout(io.StringIO()), unittest.mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(gc.main(["--repo", self.repo.root]), 2)

    # ------------------------------------------------------------ videos

    def test_the_videos_on_a_touched_page_are_listed_and_change_nothing(self):
        self.repo.write("docs/videos.json", json.dumps({
            "set-up-in-a-minute": {"title": "Set it up in a minute", "guide_id": "set-up"},
            "no-page-yet": {"title": "Grounded in the screens", "guide_id": None}}))
        self.repo.write("app/settings/screen.txt", "two\n")
        self.repo.page("docs/guide/owner/set-up.md", title="Set it up again")
        self.repo.commit()
        code, answer = self.repo.run(videos="docs/videos.json")
        self.assertEqual(code, 0, answer)
        self.assertEqual([v["video"] for v in answer["videos"]], ["set-up-in-a-minute"])
        self.assertEqual(answer["videos"][0]["files"], ["app/settings/screen.txt"])

    def test_the_flat_form_of_the_list_is_read(self):
        self.repo.write("docs/videos.yml", "# the list\nset-up-in-a-minute:\n  title: Set it up in a minute\n"
                        "  description: 'A long line that\n    wraps onto the next'\n  guide_id: set-up\n  round: 1\n")
        self.repo.write("app/settings/screen.txt", "two\n")
        self.repo.commit("x\n\nGuide-Unchanged: set-up -- a fix with nothing to see")
        code, answer = self.repo.run(videos="docs/videos.yml")
        self.assertEqual(code, 0, answer)
        self.assertEqual(answer["videos"][0]["title"], "Set it up in a minute")

    def test_a_list_that_cannot_be_read_is_reported_and_fails_nothing(self):
        self.repo.write("docs/videos.json", "{not json")
        self.repo.commit()
        code, answer = self.repo.run(videos="docs/videos.json")
        self.assertEqual(code, 0)
        self.assertIn("could not be read", answer["videos-unread"])

    def test_a_video_that_names_a_page_that_does_not_exist_is_a_problem(self):
        self.repo.write("docs/videos.json", json.dumps({"lost": {"title": "Lost", "guide_id": "gone"}}))
        self.repo.commit()
        code, answer = self.repo.run(videos="docs/videos.json")
        self.assertEqual(code, 3)
        self.assertIn("does not exist", answer["problems"][0])

    def test_no_videos_are_listed_without_a_base(self):
        self.repo.write("docs/videos.json", json.dumps({"v": {"title": "V", "guide_id": "set-up"}}))
        self.repo.write("app/settings/screen.txt", "two\n")
        self.repo.commit()
        code, answer = self.repo.run(base=None, videos="docs/videos.json")
        self.assertEqual((code, answer["videos"]), (0, []))


if __name__ == "__main__":
    unittest.main()
