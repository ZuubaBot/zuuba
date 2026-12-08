"""macos: the machine driver for a Mac.

Everything Zuuba knows about macOS is in this file: how free memory is read,
how the machine is kept awake, how a job is made to run every few minutes
(launchd), where a command goes so that every shell finds it, and how a
missing program is installed (Homebrew), and how a python.org Python is given
its root certificates. The engine calls the functions listed in drivers/README.md and
nothing else.

Settings (environment):
  ZUUBA_PYTHON             the Python background jobs run on
  ZUUBA_TEST_FREE_MEM      pretend this much memory is free (tests)
  ZUUBA_TEST_IDLE_S        pretend this many seconds since last user input (tests)
  ZUUBA_NO_KEEP_AWAKE      never keep the machine awake (tests)
  ZUUBA_LAUNCH_AGENTS_DIR  where job files are written (tests)
  ZUUBA_NO_LAUNCHCTL       write the job file but do not load it (tests)
  ZUUBA_LAUNCHCTL          the launchctl binary (tests)
  ZUUBA_APPLICATIONS_DIR   where a python.org Python's certificate installer is looked for (tests)
"""

import os
import signal
import re
import shutil
import subprocess
import sys
import time

NAME = "macos"


def stop_session_group(pid, launch_tag):
    """Stop a detached turn and its children, and confirm the group is gone."""
    if not launch_tag:
        return False
    if pid is None:
        # A watcher can exit between spawning the detached process and writing
        # the provider registry. Only a group leader with this ticket matches.
        listing = subprocess.run(["/bin/ps", "-ww", "-U", str(os.getuid()), "-o", "pid=,pgid=,command="],
                                 capture_output=True, text=True)
        if listing.returncode:
            return False
        for line in listing.stdout.splitlines():
            fields = line.split(None, 2)
            if len(fields) == 3 and fields[0] == fields[1] and launch_tag in fields[2]:
                if not stop_session_group(int(fields[0]), launch_tag):
                    return False
        return True
    if not isinstance(pid, int) or pid <= 1:
        return False
    try:
        verified = False
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                if os.getpgid(pid) != pid:
                    return True
                # A PID saved before a reboot may now belong to any program.
                # Only this invocation carries the unique tag in its arguments.
                args = subprocess.run(["/bin/ps", "-ww", "-p", str(pid), "-o", "command="],
                                      capture_output=True, text=True)
                if args.returncode:
                    return False
                if launch_tag not in args.stdout:
                    return True
                verified = True
            except ProcessLookupError:
                if not verified:
                    return True
            os.killpg(pid, sig)
            for _ in range(20):
                time.sleep(0.05)
                os.killpg(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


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


def idle_seconds():
    """Seconds since the last keyboard/mouse input on this Mac, or None if unavailable."""
    override = os.environ.get("ZUUBA_TEST_IDLE_S")
    if override is not None:
        try:
            return max(0.0, float(override))
        except ValueError:
            return None
    try:
        import ctypes
        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cg.CGEventSourceSecondsSinceLastEventType.argtypes = [ctypes.c_int32, ctypes.c_uint32]
        cg.CGEventSourceSecondsSinceLastEventType.restype = ctypes.c_double
        val = float(cg.CGEventSourceSecondsSinceLastEventType(1, 0xFFFFFFFF))
        return max(0.0, val) if val >= 0 else None
    except (OSError, AttributeError, ValueError):
        return None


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


# --- what the machine needs before Zuuba can run on it -------------------------
#
# Rows as the other drivers give them: {"what", "state", "found"}, the state
# being ok, changed, would (a run that may change things would do it), todo
# (only the user can), warn or failed. With `check` nothing is changed.

def _row(what, state, found):
    return {"what": what, "state": state, "found": found}


def this_machine():
    """Is the machine this is running on a Mac?"""
    return sys.platform == "darwin"


def _job_file(job):
    agents_dir = os.environ.get("ZUUBA_LAUNCH_AGENTS_DIR") or os.path.expanduser("~/Library/LaunchAgents")
    return os.path.join(agents_dir, job + ".plist")


def job_status(job):
    """{"installed", "loaded", "path"}: is the job's file there, and does
    launchd know the job? `loaded` is None when that cannot be asked."""
    path = _job_file(job)
    loaded = None
    if not os.environ.get("ZUUBA_NO_LAUNCHCTL"):
        launchctl = os.environ.get("ZUUBA_LAUNCHCTL") or "launchctl"
        try:
            loaded = _run([launchctl, "print", "gui/%d/%s" % (os.getuid(), job)]).returncode == 0
        except OSError:
            loaded = None
    return {"installed": os.path.isfile(path), "loaded": loaded, "path": path}


def run_job(job):
    """Run the job once, now, the way launchd runs it on its schedule: with
    launchd's own environment, not this shell's. Returns {"asked", "error"};
    asked is None when loading jobs is switched off. The caller watches for
    what the job did: launchd also says no when a scheduled run is already
    under way, and that run counts."""
    if os.environ.get("ZUUBA_NO_LAUNCHCTL"):
        return {"asked": None, "error": None}
    launchctl = os.environ.get("ZUUBA_LAUNCHCTL") or "launchctl"
    try:
        p = _run([launchctl, "kickstart", "gui/%d/%s" % (os.getuid(), job)])
    except OSError as e:
        return {"asked": False, "error": str(e)}
    return {"asked": True, "error": None if p.returncode == 0 else (p.stderr or p.stdout).strip()[:200] or None}


def put_on_path(name, target, check=False):
    """Make `name` a command every shell on this machine finds, as a link to
    `target`. Only a link is ever made or moved, never a file replaced. The
    row also carries "folder": where the command is, or would be."""
    what = "the %s command" % name
    here = shutil.which(name)
    if here and os.path.realpath(here) == os.path.realpath(target):
        return [dict(_row(what, "ok", "%s is on PATH (%s)" % (name, here)), folder=os.path.dirname(here))]
    # A link to another checkout of Zuuba (it moved) is ours to repoint; anything else is not.
    if here and not (os.path.islink(here) and os.path.realpath(here).endswith(os.path.join(os.sep, "bin", name))):
        return [dict(_row(what, "todo", "another program named %s is first on PATH (%s): move it aside, then run this "
                                        "again" % (name, here)), folder=None)]
    on_path = [os.path.realpath(d) for d in os.environ.get("PATH", "").split(os.pathsep) if d]
    home = os.path.expanduser("~")
    # The user's own folders first: they need no leave, and one that is on PATH but not made yet can be made.
    own = [os.path.join(home, ".local", "bin"), os.path.join(home, "bin")]
    wanted = [d for d in own if os.path.realpath(d) in on_path and (os.access(d, os.W_OK) or not os.path.lexists(d))]
    wanted += [d for d in ("/usr/local/bin", "/opt/homebrew/bin")
               if os.path.realpath(d) in on_path and os.path.isdir(d) and os.access(d, os.W_OK)]
    folder = os.path.dirname(here) if here else (wanted[0] if wanted else None)
    reachable = folder is not None
    folder = folder or own[0]
    link = os.path.join(folder, name)
    if check:
        return [dict(_row(what, "would", "%s is not on PATH (would link it at %s)" % (name, link)), folder=folder)]
    os.makedirs(folder, exist_ok=True)
    if os.path.islink(link):
        os.unlink(link)   # a link to a checkout of Zuuba that has moved
    os.symlink(target, link)
    if not reachable:
        return [dict(_row(what, "todo", "linked %s, but %s is not on your PATH. Add this line to your shell's profile "
                                        "(~/.zprofile), then open a new terminal: export PATH=\"%s:$PATH\""
                          % (link, folder, folder)), folder=folder)]
    return [dict(_row(what, "changed", "linked %s" % link), folder=folder)]


def install_program(program, packages=None, check=False):
    """Make sure a program a driver needs is installed, with Homebrew when
    it is not. `packages` names the package that provides it in each package
    manager ({"homebrew": ...}). Nothing is installed any other way: with no
    Homebrew, or no package named for it, installing is the user's."""
    what = "the program %s" % program
    if shutil.which(program):
        return [_row(what, "ok", "%s is installed" % program)]
    package, brew = (packages or {}).get("homebrew"), shutil.which("brew")
    if not (package and brew):
        return [_row(what, "todo", "%s is missing, and %s: install %s, then run this again"
                     % (program, "Homebrew is not installed to get it with" if package else
                        "Zuuba does not know a Homebrew package for it", program))]
    if check:
        return [_row(what, "would", "%s is missing (would install %s with Homebrew)" % (program, package))]
    p = _run([brew, "install", "-q", package])
    if p.returncode != 0 or not shutil.which(program):
        return [_row(what, "failed", "Homebrew could not install %s: %s"
                     % (package, (p.stderr or p.stdout).strip().splitlines()[-1][:200] if (p.stderr or p.stdout).strip()
                        else "it gave no reason"))]
    return [_row(what, "changed", "installed %s with Homebrew" % package)]


def _trusts_roots():
    """Does the Python this runs on trust the web's root certificates of its
    own? A Python from python.org trusts none until its certificate
    installer has run, and then cannot reach any web service."""
    import ssl
    if ssl.create_default_context().cert_store_stats().get("x509_ca"):
        return True
    folder = ssl.get_default_verify_paths().capath
    return bool(folder and os.path.isdir(folder) and os.listdir(folder))


def trust_roots(check=False):
    """Make sure the Python the `zuuba` command runs on trusts the web's root
    certificates. A python.org Python ships a certificate installer beside
    it in Applications; that is run, and nothing else is."""
    what, python = "this Python's certificates", sys.executable
    if _trusts_roots():
        return [_row(what, "ok", "%s trusts the web's certificates" % python)]
    version = "%d.%d" % sys.version_info[:2]
    fixer = os.path.join(os.environ.get("ZUUBA_APPLICATIONS_DIR") or "/Applications", "Python " + version,
                         "Install Certificates.command")
    if not os.path.isfile(fixer):
        return [_row(what, "todo", "%s trusts no root certificates, so it cannot reach the chat channel or any web "
                                   "service, and it has no certificate installer beside it. Install Python %s from "
                                   "python.org, or point SSL_CERT_FILE at a certificate bundle, then run this again"
                     % (python, version))]
    if check:
        return [_row(what, "would", "%s trusts no root certificates (would run %s)" % (python, fixer))]
    p = _run(["/bin/sh", fixer])
    if p.returncode != 0 or not _trusts_roots():
        said = (p.stderr or p.stdout).strip().splitlines()
        return [_row(what, "failed", "%s did not give %s its certificates: %s"
                     % (fixer, python, said[-1][:200] if said else "it gave no reason"))]
    return [_row(what, "changed", "ran %s: %s now trusts the web's certificates" % (fixer, python))]
