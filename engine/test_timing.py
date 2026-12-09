"""Time: the project's clock, its schedule, and whether a release may start.

Every time of day in a profile is in the profile's own zone (Europe/Lisbon in
these tests, UTC+0 in November), whatever zone the machine is in.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from testkit import World, sandbox  # noqa: E402


def at(hhmm, day=26):
    return "2026-11-%02dT%s:00+00:00" % (day, hhmm)   # 26 November 2026 is a Thursday


RUSH = {"release.never": [{"from": "12:00", "to": "14:00", "why": "busy hours"}]}


class Clock(unittest.TestCase):
    def test_the_time_is_the_projects_not_the_machines(self):
        sb = sandbox(self)
        r = sb.run("clock", ZUUBA_TEST_NOW=at("23:30"), TZ="America/Los_Angeles")
        self.assertEqual(r.status, 0, r)
        self.assertEqual((r.json["now"], r.json["weekday"], r.json["timezone"]),
                         ("2026-11-26T23:30+00:00", "thu", "Europe/Lisbon"))

    def test_quiet_hours_run_past_midnight(self):
        sb = sandbox(self)   # 22:00 to 07:00
        quiet = {t: sb.run("clock", ZUUBA_TEST_NOW=at(t)).json["quiet_hours"] for t in ("21:59", "22:00", "03:00", "06:59", "07:00")}
        self.assertEqual(quiet, {"21:59": False, "22:00": True, "03:00": True, "06:59": True, "07:00": False})

    def test_the_schedule_is_everything_the_profile_times_as_cron_lines_in_the_machines_own_zone(self):
        sb = sandbox(self)
        rows = sb.run("clock", ZUUBA_TEST_NOW=at("10:00"), TZ="UTC").json["schedule"]
        by = {}
        for row in rows:
            by.setdefault(row["job"], []).append(row)
        self.assertEqual(sorted(by), ["cloud_bill_review", "error_triage", "market_research", "morning_report", "progress_report",
                                      "usage_review"])
        self.assertEqual(by["usage_review"][0]["cron"], "30 7 * * 1")
        self.assertEqual(by["morning_report"], [{"job": "morning_report", "at": "08:00", "days": "daily", "cron": "0 8 * * *"}])
        self.assertEqual([r["cron"] for r in by["progress_report"]], ["0 11 * * *", "0 14 * * *", "0 17 * * *", "0 20 * * *"])
        self.assertEqual([r["cron"] for r in by["error_triage"]], ["0 7 * * *", "0 13 * * *", "0 19 * * *"])
        self.assertEqual(by["market_research"][0], {"job": "market_research", "at": "07:00", "days": ["mon", "thu"], "cron": "0 7 * * 1,4"})
        self.assertEqual(by["cloud_bill_review"][0]["cron"], "30 7 * * 1,4")

        # The same profile, read on a machine eight hours behind: 07:00 on a
        # Monday there is 23:00 on the Sunday here.
        west = {r["job"]: r for r in sb.run("clock", ZUUBA_TEST_NOW=at("10:00"), TZ="America/Los_Angeles").json["schedule"]}
        self.assertEqual(west["morning_report"]["cron"], "0 0 * * *")
        self.assertEqual((west["market_research"]["at"], west["market_research"]["cron"]), ("07:00", "0 23 * * 0,3"))

    def test_a_job_the_profile_turns_off_is_not_scheduled(self):
        sb = sandbox(self, **{"domain.research.days": [], "budget.cloud_bill": None, "reach.digests.progress": [],
                               "monitoring.usage_review.days": []})
        jobs = {r["job"] for r in sb.run("clock", ZUUBA_TEST_NOW=at("10:00")).json["schedule"]}
        self.assertEqual(jobs, {"morning_report", "error_triage"})

    def test_the_clock_needs_no_machine_file(self):
        sb = sandbox(self)
        os.unlink(os.path.join(sb.home, "machine.json"))
        self.assertEqual(sb.run("clock").status, 0)


class Release(unittest.TestCase):
    def check(self, box, hhmm, *args, day=26):
        r = box.run("release", "check", *args, ZUUBA_TEST_NOW=at(hhmm, day))
        self.assertEqual(r.status, 0, r)
        return r.json

    def test_a_release_may_start_only_inside_the_windows_and_outside_the_hours_that_are_never(self):
        w = World(self, **RUSH)   # windows 07:00 to 22:00
        a = w.machine("maca")
        ok = self.check(a, "10:00")
        self.assertEqual((ok["may_start"], ok["why_not"], ok["window_open"], ok["next_open"]), (True, [], True, None))
        early = self.check(a, "06:30")
        self.assertFalse(early["may_start"])
        self.assertRegex(early["why_not"][0], "outside the release windows .07:00 to 22:00.")
        self.assertEqual(early["next_open"], "2026-11-26T07:00+00:00")
        rush = self.check(a, "12:30")
        self.assertRegex(rush["why_not"][0], "no release may start .12:00 to 14:00: busy hours.")
        self.assertEqual(rush["next_open"], "2026-11-26T14:00+00:00")
        late = self.check(a, "22:00")
        self.assertEqual((late["may_start"], late["next_open"]), (False, "2026-11-27T07:00+00:00"))

    def test_a_fix_for_a_production_fault_ignores_the_windows_only_if_the_profile_says_so(self):
        w = World(self, **RUSH)
        a = w.machine("maca")
        urgent = self.check(a, "12:30", "--urgent")
        self.assertEqual((urgent["may_start"], urgent["urgent"], urgent["window_open"]), (True, True, False))
        w.push_profile(**{"release.urgent_fix_ignores_windows": False})
        a.at(at("12:31"))                                   # one watch pass fetches the change
        self.assertFalse(self.check(a, "12:32", "--urgent")["may_start"])

    def test_the_daily_limit_counts_releases_recorded_from_any_machine_by_the_projects_day(self):
        w = World(self)   # at most 2 a day
        a, b = w.machine("maca"), w.machine("macb")
        self.assertEqual(a.run("release", "record", ZUUBA_TEST_NOW=at("09:00")).json["releases_today"], 1)
        self.assertEqual(self.check(b, "10:00")["releases_today"], 1)
        b.run("release", "record", ZUUBA_TEST_NOW=at("15:00"))
        full = self.check(a, "16:00")
        self.assertEqual((full["may_start"], full["releases_today"], full["max_per_day"]), (False, 2, 2))
        self.assertRegex(full["why_not"][0], "2 of 2 releases already started today")
        self.assertTrue(self.check(a, "16:00", "--urgent")["may_start"])
        self.assertTrue(self.check(a, "09:00", day=27)["may_start"])     # a new day

    def test_the_users_hold_stops_even_an_urgent_release(self):
        w = World(self)
        a = w.machine("maca")
        a.run("hold", "on", "releases")
        held = self.check(a, "10:00", "--urgent")
        self.assertFalse(held["may_start"])
        self.assertRegex(held["why_not"][0], "on hold")
        held_ovr = self.check(a, "10:00", "--override")
        self.assertFalse(held_ovr["may_start"])
        self.assertRegex(held_ovr["why_not"][0], "on hold")

    def test_owner_override_bypasses_closed_windows_blackouts_and_daily_cap(self):
        w = World(self, **RUSH)
        a = w.machine("maca")
        a.run("release", "record", ZUUBA_TEST_NOW=at("09:00"))
        a.run("release", "record", ZUUBA_TEST_NOW=at("10:00"))
        blocked = self.check(a, "23:00")
        self.assertFalse(blocked["may_start"])
        self.assertFalse(blocked["override"])
        ovr_late = self.check(a, "23:00", "--override")
        self.assertEqual((ovr_late["may_start"], ovr_late["override"], ovr_late["why_not"]), (True, True, []))
        ovr_rush = self.check(a, "12:30", "--override")
        self.assertEqual((ovr_rush["may_start"], ovr_rush["override"], ovr_rush["why_not"]), (True, True, []))

    def test_how_the_manager_goes_about_it_is_what_it_has_earned(self):
        w = World(self)   # deploy may climb to heads_up after 3 clean runs
        a = w.machine("maca")
        first = self.check(a, "10:00")
        self.assertEqual((first["how"], first["heads_up_minutes"]), ("propose", 15))
        for _ in range(3):
            a.run("power", "clean", "deploy")
        self.assertEqual(self.check(a, "10:00")["how"], "heads_up")

    def test_with_the_code_host_out_of_reach_there_is_no_answer(self):
        w = World(self)
        a = w.machine("maca")
        a.run("install")
        from testkit import git
        git(a.repo, "remote", "set-url", "origin", os.path.join(w.root, "gone.git"))
        r = a.run("release", "check", ZUUBA_TEST_NOW=at("10:00"))
        self.assertEqual(r.status, 1)
        self.assertRegex(r.json["error"], "cannot reach origin")


if __name__ == "__main__":
    unittest.main()
