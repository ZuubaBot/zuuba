#!/usr/bin/env python3
"""launch_check: start a build once before it is sent to a store.

  android <file.aab|file.apk> [--expect-code N] [--dry-run]
          Install the very file that will be sent on an Android emulator,
          start it, and see that it stays up.
  ios <folder.app> [--dry-run]
          The same on an iOS simulator made for this run. The file a store
          gets cannot run on a simulator, so this takes a simulator build of
          the same commit: it proves the app's own code starts, not the signed
          file.

Exit status, and the last line of stdout:
  0  LAUNCH_CHECK=pass                         the build started and stayed up
  3  LAUNCH_CHECK=build-fails: <why>           do not send this build
  1  LAUNCH_CHECK=could-not-run: <why>         says nothing about the build

A build that crashes as it opens cannot report its own crash: the process dies
before anything is sent. The only place to catch it is here, before the store.
Never on a real phone: the check removes the app it finds installed.
"""

import argparse
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mobile as m  # noqa: E402
from mobile import Failure, Refusal, g, say  # noqa: E402

ANDROID_FATAL = ("FATAL EXCEPTION", "JavascriptException", "E ReactNativeJS")
IOS_FATAL = ("Fatal JS error", "RCTFatal", "Unhandled JS Exception", "*** Terminating app")
STARTED = 'Running "main"'   # what the app's runtime logs when its own code begins


class Bad(Exception):
    """The build itself failed the check."""


def hold_seconds(mob):
    """How long the app must stay up. Never under 15 seconds: a shorter look
    ends before the app's own code has loaded, and would pass anything."""
    test = os.environ.get("ZUUBA_GOLIVE_TEST_HOLD_SECONDS")
    if test:
        say("TEST: holding %s seconds" % test)
        return float(test)
    return max(15.0, float((mob.get("launch_check") or {}).get("seconds", 25)))


def run(argv, **kw):
    try:
        return subprocess.run(argv, capture_output=True, text=True, **kw)
    except FileNotFoundError:
        raise Failure("%s is not installed on this machine" % argv[0])


def tool(name, *more):
    """A tool on PATH, or inside the Android kit this machine names."""
    found = shutil.which(name)
    for root in (os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT")):
        path = os.path.join(root, *more, name) if root else None
        if not found and path and os.access(path, os.X_OK):
            found = path
    if not found:
        raise Failure("%s is not installed on this machine" % name)
    return found


def judge(log, fatal, mob, extra):
    """What the app's log says. Positive proof is asked for, not only the
    absence of an error: an app stuck on a blank screen logs nothing wrong."""
    problems = list(extra)
    for words in fatal:
        if words in log:
            problems.append("its log says: %s" % words)
    ready = (mob.get("launch_check") or {}).get("ready_line")
    if ready and ready not in log:
        problems.append("it never logged %r, the line the app writes when its first screen is up" % ready)
    elif not ready:
        say("note: no ready line is configured, so a build stuck on its opening screen would pass")
    return problems


# --- Android ----------------------------------------------------------------

def emulators(adb):
    out = run([adb, "devices"]).stdout
    return [line.split()[0] for line in out.splitlines()[1:] if line.split()[1:2] == ["device"] and line.startswith("emulator-")]


def android(artifact, mob, expect_code=None, dry=False):
    conf = m.platform_config(mob, "android")
    package = conf["package"]
    if not conf.get("activity"):
        raise Refusal("mobile.android.activity is not set: the check must know which screen to start")
    if not os.path.isfile(artifact):
        raise Failure("there is no file at %s" % artifact)
    adb = tool("adb", "platform-tools")
    serials = emulators(adb)
    if len(serials) > 1:
        raise Failure("more than one emulator is running (%s): leave one" % ", ".join(serials))
    if dry:
        say("would: %s" % ("use the running emulator %s" % serials[0] if serials else "start the emulator %s"
                           % conf.get("emulator", "(none is configured)")))
        say("would: remove %s from it, install %s, start %s and watch it for %d seconds"
            % (package, os.path.basename(artifact), conf["activity"], hold_seconds(mob)))
        return
    started, serial = None, serials[0] if serials else None
    if serial is None:
        if not conf.get("emulator"):
            raise Failure("no emulator is running, and mobile.android.emulator names none to start")
        say("starting the emulator %s" % conf["emulator"])
        started = subprocess.Popen([tool("emulator", "emulator"), "-avd", conf["emulator"], "-no-snapshot-load", "-no-boot-anim"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        limit = time.time() + 300
        while time.time() < limit:
            found = emulators(adb)
            # Seen by adb is not booted: wait for the system to say it has finished starting.
            if found and run([adb, "-s", found[0], "shell", "getprop", "sys.boot_completed"]).stdout.strip() == "1":
                serial = found[0]
                break
            time.sleep(g.poll_seconds(5))
        if serial is None:
            started.kill()
            raise Failure("the emulator %s did not finish starting in five minutes" % conf["emulator"])
    on = [adb, "-s", serial]
    work = tempfile.mkdtemp(prefix="launch-check-")
    installed = False
    try:
        run(on + ["uninstall", package])
        if "package:" + package in run(on + ["shell", "pm", "list", "packages"]).stdout.split():
            raise Failure("the copy of %s already on the emulator could not be removed: the check would start the old build" % package)
        if artifact.endswith(".aab"):
            apks = os.path.join(work, "app.apks")
            built = run([tool("bundletool"), "build-apks", "--bundle=" + artifact, "--output=" + apks, "--connected-device",
                         "--device-id=" + serial, "--local-testing", "--overwrite"])
            if "won't be signed" in built.stdout + built.stderr:
                raise Failure("this machine has no debug key, so the build cannot be installed for a test")
            if built.returncode != 0 or not os.path.isfile(apks):
                raise Bad("the bundle could not be turned into an installable app: %s" % g.last_lines(built.stderr or built.stdout))
            put = run([tool("bundletool"), "install-apks", "--apks=" + apks, "--device-id=" + serial])
        else:
            put = run(on + ["install", "-r", artifact])
        if put.returncode != 0:
            raise Bad("it does not install on a healthy emulator: %s" % g.last_lines(put.stderr or put.stdout))
        installed = True
        found = re.search(r"versionCode=(\d+)", run(on + ["shell", "dumpsys", "package", package]).stdout)
        if not found:
            raise Bad("%s is not installed after the install step" % package)
        if expect_code and found.group(1) != str(expect_code):
            # A check that starts the wrong build is worse than none: it passes while another build is sent.
            raise Failure("the build installed is number %s, not %s, the one to be sent" % (found.group(1), expect_code))
        run(on + ["logcat", "-c"])
        go = run(on + ["shell", "am", "start", "-n", "%s/%s" % (package, conf["activity"])])
        if go.returncode != 0 or "Error" in go.stdout + go.stderr:
            raise Bad("its opening screen would not start: %s" % g.last_lines(go.stdout + go.stderr))
        time.sleep(hold_seconds(mob))
        log = run(on + ["logcat", "-d"]).stdout
        extra = []
        if not run(on + ["shell", "pidof", package]).stdout.strip():
            extra.append("it is no longer running: it crashed as it opened")
        if re.search(r"Process %s .*has died" % re.escape(package), log) or "ANR in " + package in log:
            extra.append("its log says the app died or stopped answering")
        if STARTED not in log:
            extra.append("its own code never started")
        problems = judge(log, ANDROID_FATAL, mob, extra)
        if problems:
            raise Bad("; ".join(problems))
    finally:
        if installed:   # only ever remove what this run installed
            run(on + ["uninstall", package])
        if started:
            run(on + ["emu", "kill"])
        shutil.rmtree(work, ignore_errors=True)


# --- iOS --------------------------------------------------------------------

THROWAWAY = "zuuba-launch-check-"


def sweep(runtimes, dry):
    """A run killed before it tidied up leaves its simulator behind, and each
    one takes space for ever. Delete the ones whose run is gone and which are
    shut down; a live run may be between making its simulator and starting it."""
    for rows in runtimes.values():
        for d in rows:
            name, udid = str(d.get("name", "")), d.get("udid")
            owner = name[len(THROWAWAY):]
            if not name.startswith(THROWAWAY) or not owner.isdigit() or not udid or d.get("state") != "Shutdown":
                continue
            try:
                os.kill(int(owner), 0)
                continue
            except OSError:
                pass
            if dry:
                say("would: delete the simulator %s, left by a run that is gone" % name)
            else:
                say("deleting the simulator %s, left by a run that is gone" % name)
                run(["xcrun", "simctl", "delete", udid])


def crash_reports(process, since):
    """A crash report written for the app since it started. The app can die and
    be gone before its own log says why; the system's report still says so."""
    folder = os.path.join(os.path.expanduser("~"), "Library", "Logs", "DiagnosticReports")
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    found = [n for n in names if n.startswith(process) and os.path.getmtime(os.path.join(folder, n)) >= since - 1]
    return ["the system wrote a crash report for it since it started (%s)" % ", ".join(sorted(found)[:3])] if found else []


def ios(app, mob, dry=False):
    conf = m.platform_config(mob, "ios")
    try:
        with open(os.path.join(app, "Info.plist"), "rb") as fh:
            info = plistlib.load(fh)
    except (OSError, plistlib.InvalidFileException, ValueError):
        raise Failure("%s is not an app folder" % app)
    if "simulator" not in str(info.get("DTSDKName", "")):
        raise Failure("this app was built for a device, not for a simulator: build the simulator profile of the same commit")
    bundle, process = info.get("CFBundleIdentifier"), info.get("CFBundleExecutable")
    if bundle != conf["bundle_id"]:
        raise Failure("this app is %s, not %s" % (bundle, conf["bundle_id"]))
    listed = run(["xcrun", "simctl", "list", "-j", "devices", "available"])
    try:
        runtimes = json.loads(listed.stdout).get("devices", {})
    except ValueError:
        raise Failure("the simulators on this machine could not be listed")

    def version(name):
        return [int(x) for x in re.findall(r"\d+", name.rsplit("iOS", 1)[-1])]

    kind = None
    for name in sorted((r for r in runtimes if "iOS" in r), key=version, reverse=True):
        phones = [d for d in runtimes[name] if str(d.get("name", "")).startswith("iPhone")]
        if phones:
            kind = phones[-1].get("deviceTypeIdentifier")
            break
    if not kind:
        raise Failure("this machine has no iPhone simulator")
    sweep(runtimes, dry)
    if dry:
        say("would: make a simulator (%s) for this run, install %s on it, start it and watch it for %d seconds, "
            "then delete the simulator" % (kind.rsplit(".", 1)[-1], bundle, hold_seconds(mob)))
        return
    # A simulator of its own, deleted afterwards. One somebody has used can hold a
    # signed-in session that outlives the app, and a healthy build then opens somewhere else.
    made = run(["xcrun", "simctl", "create", THROWAWAY + str(os.getpid()), kind]).stdout.strip()
    if not re.match(r"^[0-9A-F-]{36}$", made):
        raise Failure("a simulator could not be made for this run")
    work = tempfile.mkdtemp(prefix="launch-check-")
    watcher = None
    try:
        if run(["xcrun", "simctl", "bootstatus", made, "-b"]).returncode != 0:
            raise Failure("the simulator did not start")
        put = run(["xcrun", "simctl", "install", made, app])
        if put.returncode != 0:
            raise Bad("it does not install on a simulator: %s" % g.last_lines(put.stderr))
        # The app's log is read from the simulator's own log, started before the app is.
        log_path = os.path.join(work, "app.log")
        with open(log_path, "w") as fh:
            watcher = subprocess.Popen(["xcrun", "simctl", "spawn", made, "log", "stream", "--style", "compact", "--level", "debug",
                                        "--predicate", 'process == "%s"' % process], stdout=fh, stderr=subprocess.DEVNULL)
        time.sleep(g.poll_seconds(2))
        started_at = time.time()
        go = run(["xcrun", "simctl", "launch", made, bundle])
        if go.returncode != 0:
            raise Bad("it would not start: %s" % g.last_lines(go.stderr))
        pid = re.search(r":\s*(\d+)\s*$", go.stdout.strip())
        time.sleep(hold_seconds(mob))
        watcher.terminate()
        watcher.wait(timeout=10)
        with open(log_path) as fh:
            log = fh.read()
        extra = []
        if not pid:
            extra.append("the simulator did not say which process the app is, so it cannot be seen to be running")
        else:
            try:
                os.kill(int(pid.group(1)), 0)
            except OSError:
                extra.append("it is no longer running: it crashed as it opened")
        extra += crash_reports(process, started_at)
        problems = judge(log, IOS_FATAL, mob, extra)
        if problems:
            raise Bad("; ".join(problems))
    finally:
        if watcher and watcher.poll() is None:
            watcher.kill()
        run(["xcrun", "simctl", "shutdown", made])
        run(["xcrun", "simctl", "delete", made])
        shutil.rmtree(work, ignore_errors=True)


def check(platform, artifact, mob, expect_code=None, dry=False):
    """Run one check; return (exit status, last line)."""
    try:
        if platform == "android":
            android(artifact, mob, expect_code, dry)
        else:
            ios(artifact, mob, dry)
    except Bad as why:
        return g.REFUSED, "LAUNCH_CHECK=build-fails: %s" % why
    except (Failure, Refusal) as why:
        return g.FAILED, "LAUNCH_CHECK=could-not-run: %s" % why
    return g.OK, "DRY RUN, nothing changed" if dry else "LAUNCH_CHECK=pass"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="launch_check.py", description="Start a build once before it is sent.")
    ap.add_argument("platform", choices=m.PLATFORMS)
    ap.add_argument("artifact")
    ap.add_argument("--expect-code")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    try:
        config = m.mobile_config(g.load_config(g.find_repo()))
    except Refusal as why:
        g.answer("LAUNCH_CHECK=could-not-run: %s" % why)
        sys.exit(g.FAILED)
    code, line = check(args.platform, os.path.abspath(args.artifact), config, args.expect_code, args.dry_run)
    g.answer(line)
    sys.exit(code)
