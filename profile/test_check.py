"""Tests for profile/check.py and the files it ships with.

  python3 -m unittest discover -s profile -p 'test_*.py'
"""

import copy
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check  # noqa: E402

HERE = check.HERE
EXAMPLE = check.load_json(os.path.join(HERE, "example.json"))
MACHINE = check.load_json(os.path.join(HERE, "example.machine.json"))
SCHEMA = check.load_json(check.PROFILE_SCHEMA)


def broken(change):
    """The example with one change applied; returns the errors it gets."""
    p = copy.deepcopy(EXAMPLE)
    change(p)
    return check.check_profile(p)


def settings(schema, root, where=""):
    """Every setting the schema defines, as (place, sub-schema), following
    references. A list's items are placed at name[]."""
    target = check.resolve(schema, root)
    if target is not None:
        yield from settings(target, root, where)
    for key, sub in schema.get("properties", {}).items():
        here = check.at(where, key)
        yield here, sub
        yield from settings(sub, root, here)
    if isinstance(schema.get("items"), dict):
        yield from settings(schema["items"], root, where + "[]")
    if isinstance(schema.get("additionalProperties"), dict):
        yield from settings(schema["additionalProperties"], root, where + ".*")


def present(data, place):
    """Does `data` hold something at `place` (in any item, for name[])?"""
    nodes = [data]
    for part in place.replace("[]", ".[]").split("."):
        nxt = []
        for node in nodes:
            if part == "[]" and isinstance(node, list):
                nxt += node
            elif part == "*" and isinstance(node, dict):
                nxt += list(node.values())
            elif isinstance(node, dict) and part in node:
                nxt.append(node[part])
        nodes = nxt
    return bool(nodes)


class ShippedFiles(unittest.TestCase):
    def test_example_is_valid(self):
        self.assertEqual(check.check_profile(EXAMPLE), [])

    def test_example_machine_file_is_valid(self):
        self.assertEqual(check.check_machine(MACHINE, EXAMPLE), [])

    def test_defaults_are_valid_as_far_as_they_go(self):
        defaults = check.load_json(os.path.join(HERE, "defaults.json"))
        self.assertEqual(check.check_profile(defaults, partial=True), [])
        self.assertNotEqual(check.check_profile(defaults), [], "defaults must not pass as a whole profile")

    def test_defaults_hold_nothing_that_is_one_projects(self):
        defaults = check.load_json(os.path.join(HERE, "defaults.json"))
        for place in ("project", "reach.timezone", "machines.in_charge", "machines.list[].name", "ai_tool",
                      "code_home.repository", "code_home.main_branch", "code_home.checks", "domain.market",
                      "code_home.review.risk_paths.[]",
                      "domain.competitors", "domain.rules", "cloud", "budget.cloud_bill"):
            self.assertFalse(present(defaults, place), "%s is an answer, not a default" % place)

    def test_schemas_use_only_keywords_the_checker_enforces(self):
        for path in (check.PROFILE_SCHEMA, check.MACHINE_SCHEMA):
            self.assertEqual(check.unsupported(check.load_json(path)), [])

    def test_every_setting_is_explained(self):
        for path in (check.PROFILE_SCHEMA, check.MACHINE_SCHEMA):
            schema = check.load_json(path)
            for place, sub in settings(schema, schema):
                self.assertTrue(sub.get("description"), "%s has no description" % place)

    def test_example_shows_every_setting(self):
        # A setting of a shared shape (a window's "why") counts once it is
        # shown in any one of the places that shape is used. One kept only so
        # old profiles stay valid ("deprecated") is never shown.
        places = {}
        for place, sub in settings(SCHEMA, SCHEMA):
            if sub.get("deprecated"):
                self.assertFalse(present(EXAMPLE, place), "the example shows %s, which nothing uses" % place)
                continue
            places.setdefault(id(sub), []).append(place)
        for group in places.values():
            self.assertTrue(any(present(EXAMPLE, place) for place in group),
                            "the example does not show %s" % " or ".join(group))

    def test_every_section_closes_its_list_of_settings(self):
        def walk(schema, where):
            if schema.get("type") == "object":
                self.assertIn("additionalProperties", schema, "%s accepts any setting" % (where or "the profile"))
            for key, sub in schema.get("properties", {}).items():
                walk(sub, check.at(where, key))
            if isinstance(schema.get("items"), dict):
                walk(schema["items"], where + "[]")
        walk(SCHEMA, "")
        for name, sub in SCHEMA["$defs"].items():
            walk(sub, "$defs." + name)

    def test_every_list_of_ai_tools_in_the_format_is_the_same(self):
        expected = SCHEMA["properties"]["ai_tool"]["properties"]["driver"]["enum"]
        tools = set(expected)
        found = {}

        def walk(node, where):
            if not isinstance(node, dict):
                return
            if isinstance(node.get("enum"), list) and (set(node["enum"]) & tools):
                found[where] = node["enum"]
            for key in ("properties", "$defs"):
                if isinstance(node.get(key), dict):
                    prefix = "$defs" if key == "$defs" else where
                    for name, sub in node[key].items():
                        walk(sub, check.at(prefix, name))
            for key in ("items", "propertyNames", "additionalProperties"):
                if isinstance(node.get(key), dict):
                    walk(node[key], check.at(where, key))

        walk(SCHEMA, "")
        self.assertGreaterEqual(set(found), {
            "ai_tool.driver",
            "ai_tool.also_install.items",
            "ai_tool.fallback.items",
            "budget.ai.by_driver.propertyNames",
            "$defs.job.driver",
            "$defs.stage.driver",
            "$defs.build_stage.driver",
        })
        for where, values in found.items():
            self.assertEqual(values, expected, where)


class SchemaPass(unittest.TestCase):
    def test_unknown_setting_is_refused_with_a_suggestion(self):
        errors = broken(lambda p: p["reach"].update(quite_hours=p["reach"].pop("quiet_hours")))
        self.assertIn("reach.quiet_hours: is missing", errors)
        self.assertTrue(any(e.startswith("reach.quite_hours: is not a setting") and "quiet_hours" in e for e in errors))

    def test_time_must_be_a_real_time(self):
        for bad in ("7:00", "24:00", "07:60", "7am", ""):
            errors = broken(lambda p: p["reach"]["digests"].update(morning=bad))
            self.assertEqual(len(errors), 1, bad)
            self.assertTrue(errors[0].startswith("reach.digests.morning:"), errors)

    def test_true_is_not_a_number(self):
        errors = broken(lambda p: p["release"].update(max_per_day=True))
        self.assertEqual(errors, ["release.max_per_day: must be a whole number, not true"])

    def test_text_is_not_a_number(self):
        errors = broken(lambda p: p["budget"]["ai"].update(day="250"))
        self.assertEqual(errors, ['budget.ai.day: must be a number, not "250"'])

    def test_limits(self):
        self.assertTrue(broken(lambda p: p["budget"]["ai"].update(day=0)))
        self.assertTrue(broken(lambda p: p["budget"]["ai"].update(warn_at_percent=100)))
        self.assertTrue(broken(lambda p: p["budget"]["ai"].update(hard_stop_percent=99)))
        self.assertTrue(broken(lambda p: p["machines"]["list"][0].update(min_free_memory_percent=101)))

    def test_choices(self):
        errors = broken(lambda p: p["release"]["powers"].update(deploy="always"))
        self.assertEqual(len(errors), 1)
        self.assertIn("propose", errors[0])
        self.assertTrue(broken(lambda p: p["reach"].update(channel="email")))
        self.assertTrue(broken(lambda p: p.update(profile_version=2)))
        self.assertTrue(broken(lambda p: p.update(profile_version=True)))

    def test_paths_stay_inside_the_project(self):
        for bad in ("/etc/passwd", "~/notes.md", "../other/file.md", "docs/../../x", ""):
            self.assertTrue(broken(lambda p: p["rulebooks"].update(project_instructions=bad)), bad)
            self.assertTrue(broken(lambda p: p["rulebooks"].update(workflow=bad)), bad)
            self.assertTrue(broken(lambda p: p["routing"]["orders"].update(idea=bad)), bad)
        self.assertEqual(broken(lambda p: p["rulebooks"].update(workflow="default")), [])
        self.assertEqual(broken(lambda p: p["rulebooks"].update(workflow="docs/my..notes.md")), [])

    def test_order_kinds_are_plain_names(self):
        errors = broken(lambda p: p["routing"]["orders"].update({"Prod Bug": "ship"}))
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("routing.orders.Prod Bug (the name):"))
        self.assertTrue(broken(lambda p: p["routing"].update(orders={})))

    def test_lists_do_not_repeat(self):
        self.assertTrue(broken(lambda p: p["monitoring"].update(triage_times=["07:00", "07:00"])))
        self.assertTrue(broken(lambda p: p["release"]["mobile"].update(platforms=["ios", "ios"])))

    def test_missing_section(self):
        self.assertEqual(broken(lambda p: p.pop("release")), ["release: is missing"])

    def test_wrong_shape_at_the_top(self):
        self.assertEqual(check.check_profile([]), ["the file: must be a block of settings, not []"])

    def test_optional_parts_may_be_left_out(self):
        def strip(p):
            for key in ("$schema", "cloud", "services"):
                p.pop(key)
            for key in ("decisions", "system_map"):
                p["rulebooks"].pop(key)
            p["budget"].pop("cloud_bill")
            p["rulebooks"].pop("feature_map")
            p["rulebooks"].pop("additions")
            p["rulebooks"].pop("test_environment")
            p["rulebooks"].pop("worker_steps")
            p["monitoring"].pop("baseline")
            for key in ("tickets_from", "usage_review", "test_accounts", "sign_in_accounts", "experiments_with"):
                p["monitoring"].pop(key)
            for key in ("commands", "surfaces", "stored_data_paths"):
                p["release"].pop(key)
            for key in ("app_paths", "store_build_paths"):
                p["release"]["mobile"].pop(key)
            p["monitoring"]["errors_from"][0].pop("reader")
            p["domain"].pop("roadmap")
            p["code_home"]["merge"].pop("prepare_command")
            p["code_home"]["checks"].pop("before_review")
            p["code_home"]["checks"].pop("release")
            p["ai_tool"].pop("stages")
            for job in ("plan", "build_small", "build_hard", "review", "research", "fix"):
                p["ai_tool"]["jobs"].pop(job)
        self.assertEqual(broken(strip), [])

    def test_stages_shape_is_checked(self):
        for where in ("plan", "build"):
            errors = broken(lambda p, w=where: p["ai_tool"]["stages"][w].update(advisor="opus"))
            self.assertTrue(any(e.startswith("ai_tool.stages.%s.advisor: is not a setting" % where) for e in errors), errors)
        hard = {"driver": "codex", "model": "gpt-6.2-sol", "effort": "xhigh"}
        for where in ("plan", "review"):
            errors = broken(lambda p, w=where: p["ai_tool"]["stages"][w].update(hard=hard))
            self.assertTrue(any(e.startswith("ai_tool.stages.%s.hard: is not a setting" % where) for e in errors), errors)
        errors = broken(lambda p: p["ai_tool"]["stages"]["build"]["hard"].update(hard=hard))
        self.assertTrue(any(e.startswith("ai_tool.stages.build.hard.hard: is not a setting") for e in errors), errors)
        for path, change in (
            ("ai_tool.stages.plan.driver:", lambda p: p["ai_tool"]["stages"]["plan"].update(driver="abacus")),
            ("ai_tool.stages.build.driver:", lambda p: p["ai_tool"]["stages"]["build"].update(driver="abacus")),
            ("ai_tool.stages.build.hard.driver:", lambda p: p["ai_tool"]["stages"]["build"]["hard"].update(driver="abacus")),
            ("ai_tool.stages.review.driver:", lambda p: p["ai_tool"]["stages"]["review"].update(driver="abacus")),
        ):
            errors = broken(change)
            self.assertEqual(len(errors), 1, errors)
            self.assertTrue(errors[0].startswith(path), errors)
        errors = broken(lambda p: p["ai_tool"]["stages"].update(on="yes"))
        self.assertEqual(errors, ['ai_tool.stages.on: must be true or false, not "yes"'])
        self.assertEqual(broken(lambda p: p["ai_tool"]["stages"].pop("on")), ["ai_tool.stages.on: is missing"])
        self.assertEqual(broken(lambda p: p["ai_tool"]["stages"]["plan"].pop("driver")),
                         ["ai_tool.stages.plan.driver: is missing"])
        self.assertEqual(broken(lambda p: p["ai_tool"]["stages"]["plan"].pop("model")),
                         ["ai_tool.stages.plan.model: is missing"])

        def minimal_stages(p):
            p["ai_tool"]["stages"]["plan"].pop("effort")
            p["ai_tool"]["stages"]["build"].pop("hard")
            p["ai_tool"]["stages"]["build"].pop("effort")
            p["ai_tool"]["stages"]["review"].pop("effort")
        self.assertEqual(broken(minimal_stages), [])


class CrossChecks(unittest.TestCase):
    def one(self, change, starts):
        errors = broken(change)
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith(starts), errors)

    def test_time_zone_must_exist(self):
        if check.known_timezone("UTC") is None:
            self.skipTest("no time zone data on this machine")
        self.one(lambda p: p["reach"].update(timezone="Pacific"), "reach.timezone:")
        self.one(lambda p: p["reach"].update(timezone="Europe/Atlantis"), "reach.timezone:")
        self.assertEqual(broken(lambda p: p["reach"].update(timezone="America/Los_Angeles")), [])

    def test_windows_cover_something(self):
        self.one(lambda p: p["reach"].update(quiet_hours={"from": "07:00", "to": "07:00"}), "reach.quiet_hours:")
        self.one(lambda p: p["release"]["never"].append({"from": "12:00", "to": "12:00"}), "release.never[1]:")

    def test_machine_in_charge_is_listed(self):
        self.one(lambda p: p["machines"].update(in_charge="tower"), "machines.in_charge:")

    def test_machine_names_differ(self):
        self.one(lambda p: p["machines"]["list"][1].update(name="desk"), "machines.list:")

    def test_takeover_outlasts_a_late_check(self):
        self.one(lambda p: p["machines"].update(takeover_minutes=9), "machines.takeover_minutes:")
        self.assertEqual(broken(lambda p: p["machines"].update(takeover_minutes=10)), [])

    def test_budget_amounts_agree(self):
        self.one(lambda p: p["budget"]["ai"].update(worker_warn=100), "budget.ai.worker_warn:")
        self.one(lambda p: p["budget"]["ai"].update(day=90), "budget.ai.worker_cap:")
        self.one(lambda p: p["machines"]["list"][1].update(ai_day_budget=251), "machines.list[1].ai_day_budget:")

    def test_cloud_bill_limit_names_its_currency(self):
        self.one(lambda p: p["budget"]["cloud_bill"].pop("currency"), "budget.cloud_bill:")
        self.one(lambda p: p["budget"]["cloud_bill"].pop("monthly_limit"), "budget.cloud_bill:")
        self.assertEqual(broken(lambda p: p["budget"].update(cloud_bill={"review": {"days": [], "time": "07:00"}})), [])

    def test_guard_names_differ(self):
        self.one(lambda p: p["code_home"]["merge"]["guards"].append(p["code_home"]["merge"]["guards"][0]),
                 "code_home.merge.guards:")

    def test_mobile_needs_its_answers(self):
        self.one(lambda p: p["release"]["mobile"].pop("platforms"), "release.mobile.platforms:")
        self.one(lambda p: p["routing"]["procedures"].pop("mobile_release"), "routing.procedures.mobile_release:")
        self.assertEqual(broken(lambda p: p["release"].update(mobile={"enabled": False})), [])

    def test_announcements_need_their_answers(self):
        self.one(lambda p: p["marketing"].pop("approver"), "marketing.approver:")
        self.one(lambda p: p["routing"]["procedures"].pop("announcement_send"),
                 "routing.procedures.announcement_send:")
        self.assertEqual(broken(lambda p: p.update(marketing={"drafts_announcements": False})), [])

    def test_staged_mode_on_needs_plan_build_and_review(self):
        def enable(p, *drop):
            p["ai_tool"]["stages"]["on"] = True
            for name in drop:
                p["ai_tool"]["stages"].pop(name)
        self.assertEqual(broken(lambda p: enable(p, "review")),
                         ["ai_tool.stages.on: staged mode is on, but review is not set"])
        self.assertEqual(broken(lambda p: enable(p, "plan", "review")),
                         ["ai_tool.stages.on: staged mode is on, but plan, review are not set"])
        self.assertEqual(broken(lambda p: enable(p, "plan", "build", "review")),
                         ["ai_tool.stages.on: staged mode is on, but plan, build, review are not set"])
        self.assertEqual(broken(lambda p: enable(p)), [])
        self.assertEqual(broken(lambda p: p["ai_tool"].update(stages={"on": False})), [])


class MachineFile(unittest.TestCase):
    def change(self, **kw):
        return check.check_machine(dict(MACHINE, **kw), EXAMPLE)

    def test_must_name_a_listed_machine(self):
        self.assertEqual(len(self.change(name="tower")), 1)

    def test_must_be_for_this_project(self):
        self.assertEqual(len(self.change(project="other")), 1)

    def test_checkout_is_a_full_path(self):
        self.assertEqual(len(self.change(checkout="code/paperboat")), 1)
        self.assertEqual(len(self.change(checkout="~/code/paperboat")), 1)

    def test_unknown_setting(self):
        self.assertEqual(len(self.change(role="main")), 1)


class CommandLine(unittest.TestCase):
    def run_check(self, *argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = check.main(list(argv))
        return code, json.loads(buf.getvalue())

    def write(self, text):
        fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        self.addCleanup(os.unlink, fh.name)
        with fh:
            fh.write(text)
        return fh.name

    def test_valid(self):
        code, result = self.run_check(os.path.join(HERE, "example.json"),
                                      "--machine", os.path.join(HERE, "example.machine.json"))
        self.assertEqual((code, result), (0, {"ok": True, "errors": []}))

    def test_partial(self):
        code, result = self.run_check(os.path.join(HERE, "defaults.json"), "--partial")
        self.assertEqual((code, result["ok"]), (0, True))

    def test_not_valid(self):
        code, result = self.run_check(os.path.join(HERE, "defaults.json"))
        self.assertEqual((code, result["ok"]), (1, False))
        self.assertIn("project: is missing", result["errors"])

    def test_machine_waits_for_a_valid_profile(self):
        code, result = self.run_check(os.path.join(HERE, "defaults.json"),
                                      "--machine", os.path.join(HERE, "example.machine.json"))
        self.assertEqual(code, 1)
        self.assertEqual(result["errors"][-1], "machine file: not checked until the profile is valid")

    def test_not_json(self):
        code, result = self.run_check(self.write("{not json"))
        self.assertEqual((code, result["ok"]), (2, False))

    def test_missing_file(self):
        code, result = self.run_check(os.path.join(HERE, "no-such-file.json"))
        self.assertEqual((code, result["ok"]), (2, False))

    def test_a_setting_written_twice(self):
        code, result = self.run_check(self.write('{"reach": {"channel": "telegram", "channel": "telegram"}}'))
        self.assertEqual(code, 2)
        self.assertIn("written twice", result["errors"][0])


class SchemaGuard(unittest.TestCase):
    def test_a_keyword_the_checker_does_not_enforce_is_refused(self):
        schema = {"type": "object", "properties": {"n": {"type": "integer", "multipleOf": 5}}}
        self.assertEqual(len(check.unsupported(schema)), 1)
        nested = {"type": "array", "items": {"type": "string", "format": "date"}}
        self.assertEqual(len(check.unsupported(nested)), 1)


if __name__ == "__main__":
    unittest.main()
