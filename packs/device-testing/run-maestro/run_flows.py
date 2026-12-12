#!/usr/bin/env python3
"""run_flows: run the app's end-to-end flows with Maestro on one named device.

  devices
      The simulators and emulators running on this machine, each free or in
      use by another run.
  run --device ID --app-id ID --out FOLDER [--ready-flow FILE] [--env KEY=VALUE ...]
      [--real-device] FLOW [FLOW ...]
      Claim the device for the whole run, check the app is on it, run the
      ready flow alone, then the flows. A flow that fails is run once more,
      alone, on the same device and build: if it passes then it is flaky, and
      flaky is not a pass. Everything is written into FOLDER, which must be
      new or empty: the runner's report, the screenshots of each failing step,
      and summary.json and summary.md.
  status --out FOLDER
      Whether the run writing into FOLDER is still going, finished, or died.

The last line of stdout, and the exit status:
  DEVICE RUN PASSED: ...          0   every flow passed the first time
  DEVICE RUN FAILED: ...          3   a flow failed, and failed again alone
  DEVICE RUN FLAKY: ...           3   a flow passed only when run again alone
  DEVICE RUN COULD NOT RUN: ...   1   says nothing about the app
  (bad usage)                     2

Never on a person's phone unless --real-device says the user named it: a flow
may clear the app's data and sign in. Values given with --env are passed to
the runner and never printed or written down.

Python standard library only, for Python 3.9 and later.
"""

import argparse
import datetime
import errno
import fcntl
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

OK, COULD_NOT, USAGE, NOT_PASSED = 0, 1, 2, 3
RESULTS = ("passed", "failed", "flaky")


class CouldNotRun(Exception):
    """The run could not say anything about the app."""


def say(text):
    print(text, file=sys.stderr, flush=True)


def lock_dir():
    # One folder for the whole machine: a device is the machine's, whichever project or checkout asks.
    return os.environ.get("ZUUBA_DEVICE_LOCK_DIR") or os.path.join(tempfile.gettempdir(), "zuuba-devices")


def run(argv, **kw):
    try:
        return subprocess.run(argv, capture_output=True, text=True, **kw)
    except FileNotFoundError:
        raise CouldNotRun("%s is not installed on this machine" % argv[0])


# --- devices ------------------------------------------------------------------

def simulators():
    """Booted iOS simulators: {id: name}."""
    p = run(["xcrun", "simctl", "list", "-j", "devices", "booted"]) if _has("xcrun") else None
    if p is None or p.returncode != 0:
        return {}
    try:
        runtimes = json.loads(p.stdout).get("devices", {})
    except ValueError:
        return {}
    return {d["udid"]: "%s (%s)" % (d.get("name", "?"), runtime.rsplit(".", 1)[-1])
            for runtime, rows in runtimes.items() for d in rows if d.get("state") == "Booted" and d.get("udid")}


def emulators():
    """Android emulators that have finished starting: {serial: name}."""
    if not _has("adb"):
        return {}
    found = {}
    for line in run(["adb", "devices"]).stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device" and parts[0].startswith("emulator-"):
            # Seen by adb is not started: the system says when it has finished.
            if run(["adb", "-s", parts[0], "shell", "getprop", "sys.boot_completed"]).stdout.strip() == "1":
                found[parts[0]] = "Android emulator"
    return found


def _has(program):
    return any(os.access(os.path.join(d, program), os.X_OK) for d in os.environ.get("PATH", "").split(os.pathsep) if d)


def holder(device):
    """Who holds the device, or None."""
    path = os.path.join(lock_dir(), device + ".lock")
    try:
        fh = open(path, "a+")
    except OSError:
        return None
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.seek(0)
        return fh.read().strip() or "another run"
    finally:
        fh.close()
    return None


def claim(device):
    """Hold the device for as long as this process lives. The system drops the
    lock when the process ends, however it ends, so a crash leaves nothing behind."""
    os.makedirs(lock_dir(), exist_ok=True)
    fh = open(os.path.join(lock_dir(), device + ".lock"), "a+")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as err:
        fh.seek(0)
        who = fh.read().strip() or "another run"
        fh.close()
        if err.errno in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
            raise CouldNotRun("the device %s is in use by %s: take another, or wait for it" % (device, who))
        raise
    fh.seek(0)
    fh.truncate()
    fh.write("the run of process %d" % os.getpid())
    fh.flush()
    return fh


def cmd_devices(_args):
    sims, emus = simulators(), emulators()
    if not sims and not emus:
        print("NO DEVICES: no simulator or emulator is running on this machine")
        return OK
    for device, name in sorted(list(sims.items()) + list(emus.items())):
        who = holder(device)
        print("%s %s: %s" % ("IN USE" if who else "FREE", device, name + (", held by " + who if who else "")))
    return OK


def app_installed(device, app_id, ios):
    if ios:
        p = run(["xcrun", "simctl", "listapps", device])
        return p.returncode == 0 and app_id in p.stdout
    p = run(["adb", "-s", device, "shell", "pm", "list", "packages"])
    return "package:" + app_id in p.stdout.split()


# --- flows --------------------------------------------------------------------

def flow_files(paths):
    files = []
    for path in paths:
        if os.path.isdir(path):
            files += sorted(glob.glob(os.path.join(path, "*.yaml")) + glob.glob(os.path.join(path, "*.yml")))
        elif os.path.isfile(path):
            files.append(path)
        else:
            raise CouldNotRun("there is no flow at %s" % path)
    if not files:
        raise CouldNotRun("no flow was found in %s" % ", ".join(paths))
    return [os.path.abspath(f) for f in files]


def flow_name(path):
    """The name the runner reports a flow by: its own `name`, else its file's."""
    with open(path) as fh:
        for line in fh:
            if line.strip() == "---":
                break
            m = re.match(r"^name:\s*(.+?)\s*$", line)
            if m:
                return m.group(1).strip("'\"")
    return os.path.splitext(os.path.basename(path))[0]


def maestro(device, files, out, envs):
    """One run of the runner. The report must say every flow it ran. What it
    prints is kept in a file, never in what this tool prints, because a flow's
    values may be in it."""
    os.makedirs(out, exist_ok=True)
    report = os.path.join(out, "report.xml")
    argv = ["maestro", "--device", device, "test", "--format", "junit", "--output", report,
            "--test-output-dir", os.path.join(out, "artifacts"), "--debug-output", os.path.join(out, "debug")]
    for pair in envs:
        argv += ["-e", pair]
    with open(os.path.join(out, "runner.log"), "w") as log:
        try:
            code = subprocess.run(argv + files, stdout=log, stderr=subprocess.STDOUT).returncode
        except FileNotFoundError:
            raise CouldNotRun("maestro is not installed on this machine")
    cases = read_report(report, code, out)
    return cases


def read_report(report, code, out):
    """{flow name: (passed, seconds, why)}. A run with no report, or a report
    that names no flow, said nothing: an empty run is not a pass. The runner's
    exit status is not documented, so it is read only beside the report."""
    try:
        root = ET.parse(report).getroot()
    except (OSError, ET.ParseError):
        raise CouldNotRun("the runner wrote no readable report (exit %d): %s" % (code, last_lines(os.path.join(out, "runner.log"))))
    cases = {}
    for case in root.iter("testcase"):
        bad = case.find("failure") if case.find("failure") is not None else case.find("error")
        status = (case.get("status") or "").upper()
        passed = bad is None and status in ("", "SUCCESS")
        why = "" if passed else ((bad.get("message") or (bad.text or "")).strip() if bad is not None else "status " + status)
        try:
            seconds = float(case.get("time") or 0)
        except ValueError:
            seconds = 0.0
        cases[case.get("name") or case.get("id") or "?"] = (passed, seconds, why.splitlines()[0][:300] if why else "")
    if not cases:
        raise CouldNotRun("the runner's report names no flow: nothing was run, which is not a pass")
    if code != 0 and all(p for p, _, _ in cases.values()):
        raise CouldNotRun("the runner ended with exit %d but its report names no failing flow: %s"
                          % (code, last_lines(os.path.join(out, "runner.log"))))
    return cases


def last_lines(path, n=3):
    try:
        with open(path) as fh:
            lines = [line.strip() for line in fh if line.strip()]
    except OSError:
        return "(no output)"
    return " | ".join(lines[-n:]) or "(no output)"


def screenshots(folder, name):
    """The screenshots the runner kept of a failing step of one flow."""
    found = []
    for path in glob.glob(os.path.join(folder, "artifacts", "**", "*.png"), recursive=True):
        parts = os.path.relpath(path, folder).split(os.sep)
        if name in parts and "screenshots" in parts:
            found.append(path)
    return sorted(found)


# --- a run --------------------------------------------------------------------

def write_state(out, **fields):
    tmp = os.path.join(out, "state.json.tmp")
    with open(tmp, "w") as fh:
        json.dump(dict(fields, pid=os.getpid()), fh)
    os.replace(tmp, os.path.join(out, "state.json"))


def cmd_run(args):
    out = os.path.abspath(args.out)
    if os.path.isdir(out) and os.listdir(out):
        print("DEVICE RUN COULD NOT RUN: %s already holds a run: give each run a folder of its own" % out)
        return COULD_NOT
    os.makedirs(out, exist_ok=True)
    write_state(out, state="running", started=now())
    line, code = "", COULD_NOT
    try:
        line, code = the_run(args, out)
    except CouldNotRun as why:
        line, code = "DEVICE RUN COULD NOT RUN: %s" % why, COULD_NOT
    finally:
        write_state(out, state="finished", finished=now(), line=line, code=code)
    print(line)
    return code


def the_run(args, out):
    for pair in args.env:
        if "=" not in pair:
            raise CouldNotRun("--env takes KEY=VALUE")
    sims, emus = simulators(), emulators()
    ios = args.device in sims
    if args.device not in sims and args.device not in emus:
        if not args.real_device:
            raise CouldNotRun("%s is not a running simulator or emulator on this machine. A person's phone is used only "
                              "when the user names it for this run (--real-device)" % args.device)
        ios = not args.device.startswith(("emulator-",)) and bool(re.match(r"^[0-9A-Fa-f-]{20,}$", args.device))
    files = flow_files(args.flows)
    ready = flow_files([args.ready_flow])[0] if args.ready_flow else None
    lock = claim(args.device)
    try:
        if not args.real_device and not app_installed(args.device, args.app_id, ios):
            raise CouldNotRun("%s is not installed on %s: install the build to test first" % (args.app_id, args.device))
        summary = {"device": args.device, "device_name": sims.get(args.device) or emus.get(args.device) or "a device the user named",
                   "app": args.app_id, "started": now(), "ready_flow": None, "flows": []}
        if ready:
            say("the ready flow, alone: %s" % os.path.basename(ready))
            cases = maestro(args.device, [ready], os.path.join(out, "ready"), args.env)
            if not all(p for p, _, _ in cases.values()):
                why = "; ".join(w for _, _, w in cases.values() if w)
                raise CouldNotRun("the app was not ready to test (the ready flow failed: %s). Nothing else was run; "
                                  "this says nothing about the change" % (why or "no reason given"))
            summary["ready_flow"] = os.path.basename(ready)
        say("the flows: %d" % len(files))
        cases = maestro(args.device, files, os.path.join(out, "first"), args.env)
        by_name = {flow_name(f): f for f in files}
        for name, (passed, seconds, why) in sorted(cases.items()):
            row = {"name": name, "file": os.path.basename(by_name.get(name, "")) or None, "seconds": seconds,
                   "result": "passed" if passed else "failed", "why": why, "screenshots": []}
            if not passed:
                row["screenshots"] = [os.path.relpath(p, out) for p in screenshots(os.path.join(out, "first"), name)]
                if name not in by_name:
                    row["again"] = "not run again: no flow file is named %s" % name
                else:
                    # Once, alone, with nothing changed. Never a third time: that is running it until it passes.
                    say("run again alone, once: %s" % name)
                    again = maestro(args.device, [by_name[name]], os.path.join(out, "again", re.sub(r"[^\w.-]+", "-", name)), args.env)
                    ok = all(p for p, _, _ in again.values())
                    row["result"] = "flaky" if ok else "failed"
                    row["again"] = "passed when run again alone" if ok else "failed again when run alone"
            summary["flows"].append(row)
        summary["finished"] = now()
        write_summary(out, summary)
        return verdict(summary)
    finally:
        lock.close()


def verdict(summary):
    rows, device = summary["flows"], summary["device"]
    failed = [r["name"] for r in rows if r["result"] == "failed"]
    flaky = [r["name"] for r in rows if r["result"] == "flaky"]
    if failed:
        return ("DEVICE RUN FAILED: %d of %d flows failed on %s (%s)" % (len(failed), len(rows), device, ", ".join(failed))
                + ("; flaky as well: %s" % ", ".join(flaky) if flaky else "")), NOT_PASSED
    if flaky:
        return ("DEVICE RUN FLAKY: %d of %d flows passed only when run again alone on %s (%s): flaky is not a pass"
                % (len(flaky), len(rows), device, ", ".join(flaky))), NOT_PASSED
    return "DEVICE RUN PASSED: %d of %d flows on %s" % (len(rows), len(rows), device), OK


def write_summary(out, summary):
    with open(os.path.join(out, "summary.json"), "w") as fh:
        json.dump(summary, fh, indent=2, sort_keys=True)
    lines = ["# Device run", "",
             "- Device: %s, %s" % (summary["device"], summary["device_name"]),
             "- App: %s" % summary["app"],
             "- Started %s, finished %s" % (summary["started"], summary["finished"]),
             "- Ready flow: %s" % (summary["ready_flow"] or "none was given"), "",
             "| Flow | Result | Seconds | Why | Run again alone | Screenshots |", "|---|---|---|---|---|---|"]
    for r in summary["flows"]:
        lines.append("| %s | %s | %.1f | %s | %s | %s |" % (r["name"], r["result"], r["seconds"], r["why"] or "", r.get("again", ""),
                                                          ", ".join(r["screenshots"])))
    with open(os.path.join(out, "summary.md"), "w") as fh:
        fh.write("\n".join(lines) + "\n")


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cmd_status(args):
    try:
        with open(os.path.join(os.path.abspath(args.out), "state.json")) as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        print("state=none: no run has written into %s" % args.out)
        return OK
    if state.get("state") == "finished":
        print("state=finished code=%s: %s" % (state.get("code"), state.get("line")))
        return OK
    try:
        os.kill(int(state.get("pid")), 0)
        print("state=running since %s" % state.get("started"))
    except (OSError, TypeError, ValueError):
        # A log that stops is not a run that finished.
        print("state=died: the run stopped without writing how it ended. Nothing it would have done after that happened")
    return OK


def parser():
    ap = argparse.ArgumentParser(prog="run_flows.py", description="Run the app's end-to-end flows on one named device.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("devices").set_defaults(fn=cmd_devices)
    r = sub.add_parser("run")
    r.add_argument("--device", required=True)
    r.add_argument("--app-id", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--ready-flow")
    r.add_argument("--env", action="append", default=[])
    r.add_argument("--real-device", action="store_true")
    r.add_argument("flows", nargs="+")
    r.set_defaults(fn=cmd_run)
    s = sub.add_parser("status")
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_status)
    return ap


if __name__ == "__main__":
    a = parser().parse_args()
    try:
        sys.exit(a.fn(a))
    except CouldNotRun as why:
        print("DEVICE RUN COULD NOT RUN: %s" % why)
        sys.exit(COULD_NOT)
