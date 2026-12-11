"""Linux machine support using the user systemd manager and local OS services."""

import os
from pathlib import Path
import re
import shutil
import signal
import ssl
import subprocess
import sys
import tempfile
import time

NAME = "linux"


def _run(args):
    return subprocess.run(args, capture_output=True, text=True, timeout=30)


def _systemctl(*args):
    return _run(["systemctl", "--user", *args])


def _error(result):
    return (result.stderr or result.stdout).strip()[:200] or f"exit status {result.returncode}"


def _row(what, state, found, **fields):
    return dict(what=what, state=state, found=found, **fields)


def this_machine():
    return sys.platform.startswith("linux")


def free_memory_percent():
    try:
        fields = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
        total = int(fields["MemTotal"].split()[0])
        available = int(fields["MemAvailable"].split()[0])
        return max(0, min(100, 100 * available // total))
    except (OSError, KeyError, ValueError, ZeroDivisionError):
        return None


def idle_seconds():
    # GNOME exposes time since the most recent input in milliseconds.
    try:
        result = _run(["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor",
                       "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
                       "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime"])
        match = re.fullmatch(r"\(uint64 (\d+),\)", result.stdout.strip())
        if result.returncode == 0 and match:
            return int(match[1]) / 1000
    except (OSError, subprocess.TimeoutExpired):
        pass

    # Other desktops may only advertise when their session became idle.
    try:
        session = os.environ.get("XDG_SESSION_ID") or "auto"
        result = _run(["loginctl", "show-session", session, "-p", "IdleHint", "-p", "IdleSinceHintMonotonic"])
        fields = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
        if result.returncode == 0:
            if fields.get("IdleHint") == "no":
                return 0.0
            if fields.get("IdleHint") == "yes" and int(fields["IdleSinceHintMonotonic"]) > 0:
                return max(0.0, time.monotonic() - int(fields["IdleSinceHintMonotonic"]) / 1_000_000)
    except (OSError, subprocess.TimeoutExpired, KeyError, ValueError):
        pass
    return None


def python_for_jobs():
    return os.environ.get("ZUUBA_PYTHON") or ("/usr/bin/python3" if Path("/usr/bin/python3").is_file()
                                               else sys.executable)


def keep_awake(seconds=None, pid=None):
    if os.environ.get("ZUUBA_NO_KEEP_AWAKE"):
        return False
    if isinstance(pid, int) and pid > 1:
        # A pidfd follows the original process even if Linux reuses its PID.
        if not hasattr(os, "pidfd_open"):
            return False
        wait = ("import os, select, sys; "
                "fd = os.pidfd_open(int(sys.argv[1])); "
                "poll = select.poll(); poll.register(fd, select.POLLIN); poll.poll()")
        command = [python_for_jobs(), "-c", wait, str(pid)]
    elif isinstance(seconds, (int, float)) and seconds > 0:
        command = ["/usr/bin/sleep", str(seconds)]
    else:
        return False
    try:
        process = subprocess.Popen(
            ["systemd-inhibit", "--what=sleep", "--mode=block", "--who=Zuuba",
             "--why=Zuuba work is running", "--", *command],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return process.wait(timeout=0.15) == 0
    except subprocess.TimeoutExpired:
        return True
    except OSError:
        return False


def _job_paths(job):
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+", job) or job in (".", ".."):
        raise ValueError("invalid job name")
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    units = config / "systemd" / "user"
    return units / (job + ".service"), units / (job + ".timer")


def _quote(value):
    # Quoting preserves one word; systemd uses percent specifiers even inside quotes.
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"').replace(
        "%", "%%").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t") + '"'


def _write_unit(path, contents):
    # Replace an entire unit; a daemon reload must never see a half-written one.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(contents)
            handle.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def install_job(job, argv, every_minutes, env, log):
    path = None
    try:
        service, timer = _job_paths(job)
        path = str(timer)
        if not argv or type(every_minutes) is not int or every_minutes < 1:
            raise ValueError("a job needs a command and a positive interval in minutes")
        if not Path(log).is_absolute() or any(char in str(log) for char in "\n\r"):
            raise ValueError("a job needs an absolute log path on one line")
        environment = "".join(f"Environment={_quote(f'{key}={value}')}\n" for key, value in sorted(env.items()))
        command = " ".join(_quote(arg) for arg in argv)
        output = str(log).replace("%", "%%")
        service.parent.mkdir(parents=True, exist_ok=True)
        Path(log).parent.mkdir(parents=True, exist_ok=True)
        _write_unit(service, f"[Service]\nType=oneshot\nExecStart=:{command}\n{environment}"
                    f"StandardOutput=append:{output}\nStandardError=inherit\n")
        _write_unit(timer, f"[Timer]\nOnActiveSec={every_minutes}min\nOnUnitInactiveSec={every_minutes}min\n"
                    "AccuracySec=1s\n\n[Install]\nWantedBy=timers.target\n")
        for args in (("daemon-reload",), ("enable", timer.name), ("restart", timer.name)):
            result = _systemctl(*args)
            if result.returncode:
                return dict(ok=False, loaded=False, path=path, error=_error(result))
        return dict(ok=True, loaded=True, path=path, error=None)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return dict(ok=False, loaded=False, path=path, error=str(exc))


def job_status(job):
    service, timer = _job_paths(job)
    loaded = None
    try:
        result = _systemctl("show", "--property=ActiveState", "--value", timer.name)
        if result.stdout.strip() in ("active", "activating", "inactive", "deactivating", "failed"):
            loaded = result.stdout.strip() in ("active", "activating")
    except (OSError, subprocess.TimeoutExpired):
        pass
    return dict(installed=service.is_file() and timer.is_file(), loaded=loaded, path=str(timer))


def run_job(job):
    try:
        service, _ = _job_paths(job)
        result = _systemctl("start", "--no-block", service.name)
        return dict(asked=result.returncode == 0, error=_error(result) if result.returncode else None)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return dict(asked=False, error=str(exc))


def put_on_path(name, target, check=False):
    what = f"the {name} command"
    existing = shutil.which(name)
    target = Path(target).resolve()
    if existing and Path(existing).resolve() == target:
        return [_row(what, "ok", f"{name} is on PATH ({existing})", folder=str(Path(existing).parent))]
    personal = [Path.home() / ".local" / "bin", Path.home() / "bin"]
    on_path = {Path(entry).resolve() for entry in os.get_exec_path() if entry}
    folder = next((entry for entry in personal if entry.resolve() in on_path), personal[0])
    link = folder / name
    if existing or (os.path.lexists(link) and link.resolve() != target):
        return [_row(what, "todo", f"another command named {name} exists at {existing or link}; move it aside",
                     folder=None)]
    if not os.path.lexists(link):
        if check:
            return [_row(what, "would", f"would link {name} at {link}", folder=str(folder))]
        try:
            folder.mkdir(parents=True, exist_ok=True)
            link.symlink_to(target)
        except OSError as exc:
            return [_row(what, "failed", str(exc), folder=str(folder))]
        state = "changed"
    else:
        state = "ok"
    if folder.resolve() not in on_path:
        return [_row(what, "todo", f"{link} is installed; add {folder} to PATH in your shell profile",
                     folder=str(folder))]
    return [_row(what, state, f"{name} is linked at {link}", folder=str(folder))]


def install_program(program, packages=None, check=False):
    what = f"the program {program}"
    if shutil.which(program):
        return [_row(what, "ok", f"{program} is installed")]
    apt = shutil.which("apt-get")
    package = (packages or {}).get("apt")
    if not apt or not package:
        return [_row(what, "todo", f"install {program} using its Linux instructions, then run this again")]
    if os.geteuid() != 0:
        return [_row(what, "todo", f"install {package} with your system package manager, then run this again")]
    if check:
        return [_row(what, "would", f"would install {package} with apt")]
    try:
        result = _run([apt, "install", "-y", "--", package])
        if result.returncode == 0 and shutil.which(program):
            return [_row(what, "changed", f"installed {package} with apt")]
        return [_row(what, "failed", f"apt could not install {package}: {_error(result)}")]
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [_row(what, "failed", str(exc))]


def trust_roots(check=False):
    what = "this Python's certificates"
    try:
        folder = ssl.get_default_verify_paths().capath
        if ssl.create_default_context().cert_store_stats().get("x509_ca") or (
                folder and any(Path(folder).iterdir())):
            return [_row(what, "ok", f"{sys.executable} trusts the web's certificates")]
    except OSError:
        pass
    return [_row(what, "todo", "install your distribution's CA certificates or set SSL_CERT_FILE to a trusted bundle")]


def _group_stopped(pid):
    for _ in range(20):
        try:
            os.killpg(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def _has_ticket(pid, ticket):
    proc = Path("/proc") / str(pid)
    try:
        return (proc.stat().st_uid == os.getuid() and os.getpgid(pid) == pid
                and ticket in (proc / "cmdline").read_bytes())
    except (FileNotFoundError, ProcessLookupError):
        return False


def stop_session_group(pid, launch_tag):
    """Stop only a detached group whose leader still carries the launch ticket."""
    if not launch_tag or (pid is not None and (not isinstance(pid, int) or pid < 2)):
        return False
    ticket = launch_tag.encode()
    try:
        candidates = [pid] if pid is not None else [int(entry.name) for entry in Path("/proc").iterdir()
                                                   if entry.name.isdecimal() and int(entry.name) > 1]
        for candidate in candidates:
            if not _has_ticket(candidate, ticket):
                continue
            try:
                os.killpg(candidate, signal.SIGTERM)
                if not _group_stopped(candidate):
                    if not _has_ticket(candidate, ticket):
                        return False
                    os.killpg(candidate, signal.SIGKILL)
                    if not _group_stopped(candidate):
                        return False
            except ProcessLookupError:
                continue
        return True
    except OSError:
        return False
