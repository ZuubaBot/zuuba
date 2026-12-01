"""macos: the machine driver for a Mac.

Everything Zuuba knows about macOS is in this file: how free memory is read,
how the machine is kept awake, and how a job is made to run every few minutes
(launchd). The engine calls the functions listed in drivers/README.md and
nothing else.

Settings (environment):
  ZUUBA_PYTHON             the Python background jobs run on
  ZUUBA_TEST_FREE_MEM      pretend this much memory is free (tests)
  ZUUBA_NO_KEEP_AWAKE      never keep the machine awake (tests)
  ZUUBA_LAUNCH_AGENTS_DIR  where job files are written (tests)
  ZUUBA_NO_LAUNCHCTL       write the job file but do not load it (tests)
  ZUUBA_LAUNCHCTL          the launchctl binary (tests)
"""

import os
import re
import shutil
import subprocess
import sys
import time

NAME = "macos"


def _run(args):
    return subprocess.run(args, capture_output=True, text=True)


def free_memory_percent():
    """The system-wide share of memory that is free; None if it cannot be read."""
    override = os.environ.get("ZUUBA_TEST_FREE_MEM")
    if override is not None:
        return int(override)
    if not shutil.which("memory_pressure"):
        return None
    m = re.search(r"free percentage:\s*(\d+)%", _run(["memory_pressure", "-Q"]).stdout)
    return int(m.group(1)) if m else None


def keep_awake(seconds=None, pid=None):
    """Keep the machine from sleeping for `seconds`, or for as long as process
    `pid` lives. Only while on mains power: on battery macOS sleeps as usual,
    and a closed lid with no display may too. True when it was asked to."""
    if os.environ.get("ZUUBA_NO_KEEP_AWAKE") or not shutil.which("caffeinate"):
        return False
    args = ["caffeinate", "-s"] + (["-w", str(pid)] if pid else ["-t", str(int(seconds))])
    subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    return True


def python_for_jobs():
    # The engine uses the standard library only; the system Python survives a
    # package manager's upgrade, which removes its own interpreter's versioned path.
    return os.environ.get("ZUUBA_PYTHON") or ("/usr/bin/python3" if os.path.exists("/usr/bin/python3") else sys.executable)


def _xml(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def install_job(job, argv, every_minutes, env, log):
    """Make `argv` run every `every_minutes` minutes under the name `job`,
    replacing a job of that name. Returns {"ok", "loaded", "path", "error"};
    `loaded` is None when loading was skipped.

    Calendar minutes, not an interval: an interval missed during sleep is
    dropped, a calendar slot fires once on wake. Never at load: the caller
    decides when the first run happens."""
    agents_dir = os.environ.get("ZUUBA_LAUNCH_AGENTS_DIR") or os.path.expanduser("~/Library/LaunchAgents")
    os.makedirs(agents_dir, exist_ok=True)
    plist = os.path.join(agents_dir, job + ".plist")
    body = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{job}</string>
  <key>ProgramArguments</key>
  <array>{argv}</array>
  <key>StartCalendarInterval</key>
  <array>{minutes}</array>
  <key>RunAtLoad</key><false/>
  <key>EnvironmentVariables</key>
  <dict>{env}</dict>
  <key>StandardOutPath</key><string>{log}</string>
  <key>StandardErrorPath</key><string>{log}</string>
</dict>
</plist>
""".format(job=_xml(job),
           argv="".join("<string>%s</string>" % _xml(a) for a in argv),
           minutes="".join("<dict><key>Minute</key><integer>%d</integer></dict>" % m
                           for m in range(0, 60, every_minutes)),
           env="".join("<key>%s</key><string>%s</string>" % (_xml(k), _xml(v)) for k, v in sorted(env.items())),
           log=_xml(log))
    with open(plist, "w") as fh:
        fh.write(body)
    if os.environ.get("ZUUBA_NO_LAUNCHCTL"):
        return {"ok": True, "loaded": None, "path": plist, "error": None}
    launchctl = os.environ.get("ZUUBA_LAUNCHCTL") or "launchctl"
    uid = str(os.getuid())
    _run([launchctl, "bootout", "gui/%s/%s" % (uid, job)])
    err = ""
    for _attempt in range(3):  # bootout then bootstrap can race ("operation already in progress")
        p = _run([launchctl, "bootstrap", "gui/" + uid, plist])
        if p.returncode == 0:
            return {"ok": True, "loaded": True, "path": plist, "error": None}
        err = (p.stderr or p.stdout).strip()[:200]
        time.sleep(1.0)
    return {"ok": False, "loaded": False, "path": plist, "error": err}
