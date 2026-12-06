"""The review guard: how big a change is, whether it needs a reviewer of its
own, and whether it may merge.

A change is measured in lines of code and code files, leaving out what the
profile lists as not code. A verdict is recorded on the change, on the code
host, for the commit that was its head: a commit pushed afterwards leaves the
change without one. Past the largest size a change must say why it is one.

The code host's tool is a stand-in (testkit.STUB_GH). In these tests the
profile's sizes are 300 lines and 4 files for a reviewer, 1000 and 1500 lines
for one change, and its risk paths are db/migrations, src/auth and src/billing.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review  # noqa: E402
from testkit import World, git, sandbox  # noqa: E402

HEAD = "a" * 40
NEXT = "b" * 40


def change(box, n, files, **meta):
    """A change on the stand-in code host: files as (path, added, removed)."""
    data = dict({"number": n, "state": "OPEN", "isDraft": False, "baseRefName": "main", "headRefName": "feature-%s" % n,
                 "headRefOid": HEAD, "title": "Change %s" % n, "body": "",
                 "files": [{"path": p, "additions": a, "deletions": d} for p, a, d in files]}, **meta)
    with open(os.path.join(box.dir, "pr-%s.json" % n), "w") as fh:
        json.dump(data, fh)
    return data


def reviews(box, n, rows=None):
    path = os.path.join(box.dir, "pr-%s-reviews.json" % n)
    if rows is not None:
        with open(path, "w") as fh:
            json.dump(rows, fh)
    if not os.path.exists(path):
        return []
    with open(path) as fh:
        return json.load(fh)


def gh_calls(box):
    with open(os.path.join(box.dir, "gh.log")) as fh:
        return [json.loads(line) for line in fh]


BIG = [("src/cart.py", 200, 101)]                      # 301 lines: one over the size
SMALL = [("src/cart.py", 200, 100)]                    # 300 lines: at it, not over


class Patterns(unittest.TestCase):
    def test_a_star_stays_inside_one_folder_name_and_two_stars_cross_folders(self):
        def hit(pattern, path):
            return bool(review.pattern_re(pattern).match(path))
        self.assertTrue(hit("*.md", "README.md"))
        self.assertFalse(hit("*.md", "docs/guide.md"))
        self.assertTrue(hit("**/*.md", "docs/deep/guide.md"))
        self.assertTrue(hit("docs/**", "docs/a/b.png"))
        self.assertFalse(hit("docs/**", "src/docs/a.py"))
        self.assertTrue(hit("db/migrations/**", "db/migrations/007_add.sql"))
        self.assertFalse(hit("db/migrations/**", "db/migrations.py"))
        self.assertTrue(hit("**/package-lock.json", "web/package-lock.json"))
        self.assertTrue(hit("src/auth/", "src/auth/tokens/rotate.py"))   # a folder means everything under it
        self.assertFalse(hit("src/a?th/x.py", "src/a/th/x.py"))
        self.assertFalse(hit("src/auth.py", "src/authXpy"))             # a dot is a dot


class Size(unittest.TestCase):
    def test_a_change_is_measured_in_lines_of_code_and_code_files_leaving_out_what_is_not_code(self):
        sb = sandbox(self)
        change(sb, 7, [("src/cart.py", 40, 10), ("src/cart_test.py", 25, 0), ("README.md", 400, 0),
                       ("docs/plans/cart.txt", 900, 0), ("web/package-lock.json", 5000, 4000), ("art/logo.png", 0, 0)])
        r = sb.run("review", "size", "--pr", "7")
        self.assertEqual(r.status, 0, r)
        self.assertEqual((r.json["lines"], r.json["files"], r.json["left_out"]), (75, 2, 4))
        self.assertEqual((r.json["pr"], r.json["head"], r.json["needs_reviewer"], r.json["large"]), (7, HEAD, False, False))
        # The project decides what is not code: with nothing listed, everything counts.
        sb.set(**{"code_home.review.not_code": []})
        self.assertEqual(sb.run("review", "size", "--pr", "7").json["files"], 6)

    def test_a_listing_that_arrives_in_pages_is_read_whole(self):
        sb = sandbox(self)
        change(sb, 7, [("src/a%d.py" % i, 10, 0) for i in range(7)])   # the stand-in pages after two files
        self.assertEqual(sb.run("review", "size", "--pr", "7").json["files"], 7)

    def test_with_no_change_named_it_measures_what_this_branch_has_committed_that_the_main_branch_has_not(self):
        w = World(self)
        a = w.machine("maca")
        git(a.repo, "checkout", "-q", "-b", "feature")
        os.makedirs(os.path.join(a.repo, "src"))
        with open(os.path.join(a.repo, "src", "cart.py"), "w") as fh:
            fh.write("x = 1\n" * 30)
        with open(os.path.join(a.repo, "NOTES.md"), "w") as fh:
            fh.write("words\n" * 500)
        git(a.repo, "mv", "a.txt", "renamed.txt")                        # a rename alone is no lines
        git(a.repo, "add", ".")
        git(a.repo, "commit", "-q", "-m", "cart")
        with open(os.path.join(a.repo, "src", "later.py"), "w") as fh:   # not committed: not part of the change yet
            fh.write("y = 2\n")
        r = a.run("review", "size")
        self.assertEqual(r.status, 0, r)
        self.assertEqual((r.json["lines"], r.json["files"], r.json["left_out"], r.json["against"]),
                         (30, 2, 1, "origin/main"))
        # From a worktree too, and against another base for a change stacked on one.
        self.assertEqual(a.run("review", "size", "--base", "feature").json["lines"], 0)
        self.assertEqual(a.run("review", "size", "--base", "no-such-branch").status, 1)

    def test_size_says_when_a_change_is_large_before_it_is_opened(self):
        sb = sandbox(self)
        change(sb, 7, [("src/cart.py", 1001, 0)])
        r = sb.run("review", "size", "--pr", "7").json
        self.assertTrue(r["large"])
        self.assertRegex(r["notes"][0], "1001 lines of code is a large change .more than 1000.: it still lands as one "
                                        "change up to 1500")
        self.assertNotIn("several", r["notes"][0])
        change(sb, 8, [("src/cart.py", 1000, 0)])
        self.assertEqual(sb.run("review", "size", "--pr", "8").json["notes"], [])


class Needs(unittest.TestCase):
    def needs(self, files, **profile):
        sb = sandbox(self, **profile)
        change(sb, 7, files)
        r = sb.run("review", "needs", "7")
        self.assertEqual(r.status, 0, r)
        return r.json

    def test_more_lines_of_code_than_the_profile_allows_gets_a_reviewer_of_its_own(self):
        over = self.needs(BIG)
        self.assertTrue(over["needs_reviewer"])
        self.assertEqual(over["why"], ["301 lines of code, more than 300"])
        self.assertEqual(self.needs(SMALL)["why"], [])
        self.assertTrue(self.needs(SMALL, **{"code_home.review.own_reviewer_over_lines": 299})["needs_reviewer"])

    def test_so_does_a_change_that_touches_as_many_code_files_as_the_profile_says(self):
        four = self.needs([("src/a.py", 1, 0), ("src/b.py", 1, 0), ("src/c.py", 1, 0), ("src/d.py", 1, 0)])
        self.assertEqual(four["why"], ["4 code files, and 4 or more get a reviewer"])
        three_and_a_doc = self.needs([("src/a.py", 1, 0), ("src/b.py", 1, 0), ("src/c.py", 1, 0), ("d.md", 1, 0)])
        self.assertFalse(three_and_a_doc["needs_reviewer"])

    def test_one_line_on_a_risk_path_gets_a_reviewer_and_a_document_there_does_not(self):
        risky = self.needs([("src/auth/session.py", 1, 0)])
        self.assertEqual(risky["why"], ["touches src/auth/session.py, a risk path (src/auth/**)"])
        self.assertFalse(self.needs([("src/auth/README.md", 300, 0)])["needs_reviewer"])
        self.assertFalse(self.needs([("src/author.py", 1, 0)])["needs_reviewer"])
        # Which paths are risky is the project's answer, not Zuuba's.
        self.assertFalse(self.needs([("src/auth/session.py", 1, 0)], **{"code_home.review.risk_paths": []})["needs_reviewer"])


class Verdict(unittest.TestCase):
    def test_a_change_that_needs_no_reviewer_may_merge_and_nobody_is_asked_for_its_reviews(self):
        sb = sandbox(self)
        change(sb, 7, SMALL)
        r = sb.run("review", "check", "7")
        self.assertEqual(r.status, 0, r)
        self.assertEqual((r.json["may_merge"], r.json["why_not"], r.json["needs_reviewer"]), (True, [], False))
        self.assertFalse(any("reviews" in " ".join(c) for c in gh_calls(sb)))

    def test_a_change_that_needs_a_reviewer_may_not_merge_until_a_verdict_is_recorded_for_its_head(self):
        sb = sandbox(self)
        change(sb, 7, BIG)
        refused = sb.run("review", "check", "7")
        self.assertEqual(refused.status, 3, refused)                    # a refusal, not "could not answer"
        self.assertFalse(refused.json["may_merge"])
        self.assertRegex(refused.json["why_not"][0], "needs a reviewer of its own .301 lines of code, more than 300. "
                                                     "and no clean verdict is recorded for its head aaaaaaaaa")

        rec = sb.run("review", "record", "7", "--by", "the reviewer")
        self.assertEqual((rec.status, rec.json["recorded"], rec.json["head"]), (0, True, HEAD))
        # It is a review on the change itself, on that exact commit, where every machine reads it.
        post = next(c for c in gh_calls(sb) if "POST" in c)
        self.assertEqual(post[:4], ["api", "--method", "POST", "repos/example-founder/paperboat/pulls/7/reviews"])
        self.assertIn("commit_id=" + HEAD, post)
        self.assertIn("event=COMMENT", post)
        self.assertRegex(reviews(sb, 7)[0]["body"], "Zuuba review: clean verdict for a{40}\\.\nReviewed by: the reviewer")

        ok = sb.run("review", "check", "7")
        self.assertEqual((ok.status, ok.json["may_merge"], ok.json["reviewed"]), (0, True, True))
        self.assertEqual(ok.json["verdict"]["kind"], "clean")

    def test_a_commit_pushed_after_the_verdict_needs_a_verdict_of_its_own(self):
        sb = sandbox(self)
        change(sb, 7, BIG)
        sb.run("review", "record", "7")
        change(sb, 7, BIG, headRefOid=NEXT)                             # a fix was pushed
        moved = sb.run("review", "check", "7")
        self.assertEqual(moved.status, 3)
        self.assertRegex(moved.json["why_not"][0], "no clean verdict is recorded for its head bbbbbbbbb. The verdict "
                                                   "on record is for aaaaaaaaa; the change has new commits since")
        sb.run("review", "record", "7")
        self.assertTrue(sb.run("review", "check", "7").json["may_merge"])
        self.assertEqual(len(reviews(sb, 7)), 2)

    def test_recording_twice_records_once_and_a_verdict_for_a_head_the_change_has_left_is_refused(self):
        sb = sandbox(self)
        change(sb, 7, BIG)
        self.assertTrue(sb.run("review", "record", "7", "--head", HEAD[:12]).json["recorded"])
        again = sb.run("review", "record", "7")
        self.assertEqual((again.json["recorded"], again.json["already"]), (False, True))
        self.assertEqual(len(reviews(sb, 7)), 1)

        change(sb, 7, BIG, headRefOid=NEXT)
        late = sb.run("review", "record", "7", "--head", HEAD)          # the reviewer read the old head
        self.assertEqual((late.status, late.json["recorded"]), (3, False))
        self.assertRegex(late.json["error"], "the change moved: its head is now bbbbbbbbb, not the aaaaaaaaa")
        self.assertEqual(len(reviews(sb, 7)), 1)

        change(sb, 8, BIG, state="MERGED")
        self.assertRegex(sb.run("review", "record", "8").json["error"], "MERGED")
        self.assertEqual(sb.run("review", "record").status, 2)

    def test_only_a_verdict_from_someone_the_repository_lets_in_counts(self):
        sb = sandbox(self)
        change(sb, 7, BIG)
        line = "Zuuba review: clean verdict for %s." % HEAD
        reviews(sb, 7, [{"user": {"login": "passer-by"}, "author_association": "NONE", "state": "COMMENTED",
                         "commit_id": HEAD, "body": line}])
        self.assertEqual(sb.run("review", "check", "7").status, 3)
        # Nor does a line that names one commit on a review made of another.
        reviews(sb, 7, [{"user": {"login": "owner"}, "author_association": "OWNER", "state": "COMMENTED",
                         "commit_id": NEXT, "body": line}])
        self.assertEqual(sb.run("review", "check", "7").status, 3)
        reviews(sb, 7, [{"user": {"login": "owner"}, "author_association": "COLLABORATOR", "state": "COMMENTED",
                         "commit_id": HEAD, "body": "Looks fine.\n" + line}])
        self.assertTrue(sb.run("review", "check", "7").json["may_merge"])

    def test_a_persons_approval_of_the_head_commit_is_a_verdict_and_of_an_older_commit_is_not(self):
        sb = sandbox(self)
        change(sb, 7, BIG)
        approval = {"user": {"login": "owner"}, "author_association": "OWNER", "state": "APPROVED", "body": ""}
        reviews(sb, 7, [dict(approval, commit_id=NEXT)])
        self.assertEqual(sb.run("review", "check", "7").status, 3)
        reviews(sb, 7, [dict(approval, commit_id=HEAD)])
        ok = sb.run("review", "check", "7").json
        self.assertEqual((ok["may_merge"], ok["verdict"]["kind"], ok["verdict"]["by"]), (True, "approved", "owner"))

    def test_a_person_who_asks_for_changes_on_the_head_commit_takes_the_verdict_away_until_a_new_one(self):
        sb = sandbox(self)
        change(sb, 7, BIG)
        sb.run("review", "record", "7")
        objection = {"user": {"login": "owner"}, "author_association": "OWNER", "state": "CHANGES_REQUESTED",
                     "commit_id": HEAD, "body": "The total is wrong for refunds."}
        reviews(sb, 7, reviews(sb, 7) + [objection])
        held = sb.run("review", "check", "7")
        self.assertEqual((held.status, held.json["reviewed"]), (3, False))
        self.assertRegex(held.json["why_not"][0], "owner asked for changes on its head aaaaaaaaa")
        # Recording over a person's objection is not an answer to it: the fix is a new commit.
        over = sb.run("review", "record", "7")
        self.assertEqual((over.status, over.json["recorded"]), (3, False))
        self.assertRegex(over.json["error"], "owner asked for changes on this commit. Push the fix")
        change(sb, 7, BIG, headRefOid=NEXT)
        self.assertTrue(sb.run("review", "record", "7").json["recorded"])
        self.assertEqual(sb.run("review", "check", "7").status, 0)
        # From a passer-by a request for changes takes nothing away.
        change(sb, 8, BIG)
        sb.run("review", "record", "8")
        reviews(sb, 8, reviews(sb, 8) + [dict(objection, author_association="NONE")])
        self.assertEqual(sb.run("review", "check", "8").status, 0)

    def test_the_users_word_to_merge_without_a_review_is_recorded_on_the_change_and_shown(self):
        sb = sandbox(self)
        change(sb, 7, BIG)
        w = sb.run("review", "record", "7", "--waive", "production is down and the fix is one line")
        self.assertEqual((w.json["recorded"], w.json["kind"]), (True, "waived"))
        self.assertRegex(reviews(sb, 7)[0]["body"],
                         "Zuuba review: waived on the user's word for a{40}\\.\nWhy: production is down")
        ok = sb.run("review", "check", "7").json
        self.assertTrue(ok["may_merge"])
        self.assertEqual(ok["notes"], ["the review was waived on the user's word"])
        # A real verdict can still follow a waiver.
        self.assertTrue(sb.run("review", "record", "7").json["recorded"])
        self.assertEqual(sb.run("review", "check", "7").json["verdict"]["kind"], "clean")

    def test_a_closed_change_or_a_draft_may_not_merge(self):
        sb = sandbox(self)
        change(sb, 7, SMALL, state="CLOSED")
        self.assertRegex(sb.run("review", "check", "7").json["why_not"][0], "the change is CLOSED")
        change(sb, 8, SMALL, isDraft=True)
        self.assertRegex(sb.run("review", "check", "8").json["why_not"][0], "still a draft")

    def test_with_no_change_named_it_checks_the_change_of_the_branch_checked_out_here(self):
        sb = sandbox(self)
        change(sb, "current", BIG, number=31)
        change(sb, 31, BIG, number=31)
        r = sb.run("review", "check")
        self.assertEqual((r.status, r.json["pr"]), (3, 31))
        self.assertEqual(gh_calls(sb)[0][:3], ["pr", "view", "--json"])
        # A change can be named by its address too.
        self.assertEqual(sb.run("review", "needs", "https://host.example/o/r/pull/31").json["pr"], 31)

    def test_when_the_code_host_cannot_be_asked_there_is_no_answer_either_way(self):
        sb = sandbox(self)
        change(sb, 7, BIG)
        r = sb.run("review", "check", "7", STUB_GH_DOWN="1")
        self.assertEqual(r.status, 1)                                   # neither "may merge" nor a refusal
        self.assertNotIn("may_merge", r.json)
        self.assertRegex(r.json["error"], "code host did not answer")
        self.assertEqual(sb.run("review", "check", "99").status, 1)     # no such change
        self.assertEqual(sb.run("review", "record", "7", STUB_GH_DOWN="1").status, 1)
        self.assertEqual(reviews(sb, 7), [])

    def test_the_guard_needs_no_machine_file_so_it_runs_on_the_code_hosts_own_runners(self):
        sb = sandbox(self)
        os.unlink(os.path.join(sb.home, "machine.json"))
        change(sb, 7, BIG)
        self.assertEqual(sb.run("review", "check", "7").status, 3)
        self.assertEqual(sb.run("review", "size", "--pr", "7").status, 0)


class Ceiling(unittest.TestCase):
    def check(self, lines, body="", **profile):
        sb = sandbox(self, **profile)
        change(sb, 7, [("src/cart.py", lines, 0)], body=body)
        sb.run("review", "record", "7")                                 # reviewed: only the size is in question
        return sb.run("review", "check", "7")

    def test_past_the_large_size_the_author_is_told_and_the_change_still_merges(self):
        at = self.check(1000)
        self.assertEqual((at.status, at.json["notes"]), (0, []))
        over = self.check(1001)
        self.assertEqual(over.status, 0)
        self.assertRegex(over.json["notes"][0], "1001 lines of code is a large change")
        self.assertEqual(self.check(1500).status, 0)

    def test_past_the_largest_size_a_change_is_refused_unless_its_description_says_why_or_how_it_splits(self):
        refused = self.check(1501, body="Adds the cart.")
        self.assertEqual(refused.status, 3)
        self.assertRegex(refused.json["why_not"][0], "1501 lines of code is past the largest one change may be .1500.*"
                                                     "One change because: .*Split plan: ")
        for body in ("Adds the cart.\n\nOne change because: the schema and its readers cannot land apart.",
                     "- split plan: part 2 of 3; the clients follow in two more changes",
                     "**One change because:** generated from the new schema in one go"):
            self.assertEqual(self.check(1501, body=body).status, 0, body)

    def test_a_reason_left_empty_or_only_mentioned_is_not_a_reason(self):
        for body in ("One change because:", "One change because:   \nnext line", "we have no split plan: sorry",
                     "see the One change because rule", "**Split plan:**"):
            self.assertEqual(self.check(1501, body=body).status, 3, body)

    def test_the_sizes_are_the_profiles_and_what_is_not_code_does_not_count_towards_them(self):
        self.assertEqual(self.check(1501, **{"code_home.review.largest_change_lines": 2000}).status, 0)
        sb = sandbox(self)
        change(sb, 7, [("docs/handbook.md", 9000, 0), ("src/cart.py", 10, 0)])
        r = sb.run("review", "check", "7")
        self.assertEqual((r.status, r.json["notes"], r.json["lines"]), (0, [], 10))


class AtTheMerge(unittest.TestCase):
    def test_check_pr_is_not_landable_while_the_change_lacks_the_review_it_needs(self):
        sb = sandbox(self)
        change(sb, 8, BIG)
        r = sb.run("check-pr", "8", HEAD)
        self.assertEqual(r.status, 0, r)
        self.assertFalse(r.json["landable"])
        self.assertRegex(r.json["why_not"], "needs a reviewer of its own")
        self.assertEqual((r.json["review"]["needs_reviewer"], r.json["review"]["reviewed"]), (True, False))
        sb.run("review", "record", "8")
        ok = sb.run("check-pr", "8", HEAD).json
        self.assertEqual((ok["landable"], ok["why_not"], ok["review"]["reviewed"]), (True, None, True))
        # With the code host out of reach it answers nothing: the manager lands nothing.
        self.assertEqual(sb.run("check-pr", "8", HEAD, STUB_GH_DOWN="1").status, 1)


if __name__ == "__main__":
    unittest.main()
