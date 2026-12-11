"""Exercise the Linux driver without credentials, real user units, or package installs."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import context
import testkit as k
from test_up import stand_ins


class LinuxDriver(unittest.TestCase):
    def setUp(self):
        self.driver = context.load_driver("linux", "machine")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        env = patch.dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / "config"),
                         PATH=os.pathsep.join([str(self.home / ".local" / "bin"), os.defpath]))
        env.start()
        self.addCleanup(env.stop)

    def test_timer_install_and_reinstall_never_start_the_service(self):
        log = self.home / "a log %name"
        command = ["/usr/bin/printf", "%s", "$value", 'with "quotes" and a space']
        result = subprocess.CompletedProcess([], 0, "", "")
        with patch.object(self.driver, "_systemctl", return_value=result) as ctl:
            for _ in range(2):
                job = self.driver.install_job("zuuba.demo.watch", command, 7, {"TEST": "a % b"}, log)
                self.assertTrue(job["ok"], job)
            self.assertEqual([call.args[0] for call in ctl.call_args_list],
                             ["daemon-reload", "enable", "restart"] * 2)
        timer = Path(job["path"])
        service = timer.with_suffix(".service")
        self.assertIn("OnActiveSec=7min", timer.read_text())
        self.assertIn("OnUnitInactiveSec=7min", timer.read_text())
        self.assertIn('ExecStart=:"/usr/bin/printf" "%%s" "$value" "with \\"quotes\\" and a space"',
                      service.read_text())
        self.assertIn('Environment="TEST=a %% b"', service.read_text())
        with patch.object(self.driver, "_systemctl", return_value=result) as ctl:
            self.assertTrue(self.driver.run_job("zuuba.demo.watch")["asked"])
            ctl.assert_called_once_with("start", "--no-block", "zuuba.demo.watch.service")

    def test_unavailable_systemd_reports_failure(self):
        with patch.object(self.driver, "_systemctl", side_effect=FileNotFoundError("no systemctl")):
            result = self.driver.install_job("zuuba.demo.watch", ["/usr/bin/true"], 1, {}, self.home / "log")
            self.assertFalse(result["ok"])
            self.assertIn("no systemctl", result["error"])
            self.assertIsNone(self.driver.job_status("zuuba.demo.watch")["loaded"])

    def test_command_preview_is_read_only_and_install_is_repeatable(self):
        target = self.home / "zuuba"
        target.write_text("#!/bin/sh\n")
        target.chmod(0o755)
        self.assertEqual(self.driver.put_on_path("zuuba", target, check=True)[0]["state"], "would")
        self.assertFalse((self.home / ".local").exists())
        self.assertEqual(self.driver.put_on_path("zuuba", target)[0]["state"], "changed")
        self.assertEqual(self.driver.put_on_path("zuuba", target)[0]["state"], "ok")
        existing = self.home / ".local" / "bin" / "other"
        existing.write_text("owned by the user")
        self.assertEqual(self.driver.put_on_path("other", target)[0]["state"], "todo")
        self.assertEqual(existing.read_text(), "owned by the user")

    def test_input_idletime_uses_milliseconds(self):
        result = subprocess.CompletedProcess([], 0, "(uint64 2250,)\n", "")
        with patch.object(self.driver, "_run", return_value=result):
            self.assertEqual(self.driver.idle_seconds(), 2.25)

    def test_process_stop_checks_the_ticket_before_signaling(self):
        with patch.object(self.driver, "_has_ticket", return_value=False), \
                patch.object(self.driver.os, "killpg") as kill:
            self.assertTrue(self.driver.stop_session_group(500, "old-ticket"))
            kill.assert_not_called()
        with patch.object(self.driver, "_has_ticket", side_effect=[True, False]), \
                patch.object(self.driver, "_group_stopped", return_value=False), \
                patch.object(self.driver.os, "killpg") as kill:
            self.assertFalse(self.driver.stop_session_group(500, "old-ticket"))
            kill.assert_called_once_with(500, self.driver.signal.SIGTERM)

    @unittest.skipUnless(sys.platform.startswith("linux"), "requires a Linux host")
    def test_up_preview_recognizes_profiled_linux_standby_without_installing_it(self):
        profile = k.profile()
        machines = profile["machines"]["list"]
        standby = machines[1]["name"]
        machines[1]["type"] = "linux"
        world = k.World(self, **{"machines.list": machines})
        box = stand_ins(world.machine(standby, install=False))
        result = box.run("up", "--name", standby, "--check")
        self.assertIsNotNone(result.json, result)
        self.assertFalse(any("no driver" in row["found"] or "not one" in row["found"]
                             for row in result.json["steps"]), result)
        self.assertTrue(any(row["what"] == "the zuuba command" and row["state"] == "would"
                            for row in result.json["steps"]), result)
        self.assertFalse((Path(box.user_home) / ".config" / "systemd").exists())
        self.assertFalse((Path(box.home) / "machine.json").exists())
