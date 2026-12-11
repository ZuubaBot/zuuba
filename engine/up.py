"""up: bring Zuuba up on this machine, and bring it up to date.

One command does everything a machine needs before the manager can run there.
It is safe to run again at any time: whatever is already in place is left as
it is, and the Zuuba session this machine runs is replaced by a fresh one,
never joined by a second.

  up [--name NAME] [--check] [--no-update] [--tool NAME]

The steps, in order. Each says what it found, in one line:

  tools      the AI tool is installed and signed in; so is the code host's tool
  updates    the AI tool, Zuuba's own checkout and the project's checkout are
             brought up to date (a checkout only ever fast-forward)
  command    `zuuba` is a command every shell on the machine finds, and the
             Python it runs on trusts the web's root certificates
  skills     the manager's skill and the shipped playbooks are where the AI
             tool looks for skills
  hooks      the AI tool's hooks are wired; git's hooks point at the guards
  machine    which of the profile's machines this is, and its watcher job
  machines   with more than one machine: sessions on them can message each other
  chat       the chat channel's bridge is ready, switched off for every session
             but the manager's, and holds a secret the channel accepts
  restart    one restart through one watch pass
  watcher    the watcher is run once by the background job runner itself, to
             prove it works from there and not only from this shell
  pairing    the user's phone is paired, by a code typed here

Before the project has a profile there is nothing to say which machine this
is, so the run ends after `hooks` and says what comes next: the setup
playbook. `--tool` names the AI tool then, when Zuuba ships more than one.

--check changes nothing, anywhere: every step says what it finds and what a
real run would do about it.

Two things are only ever typed by the user at this machine's own terminal: the
chat channel's secret and a pairing code. Neither can be passed on the command
line, and with no terminal neither is asked for. A session, or a message, can
therefore start this command but cannot pair a device or hand it a secret.
The secret goes straight to the chat channel's driver, which keeps it where
the bridge reads it and nowhere else.

What belongs to one AI tool, one chat channel or one kind of machine is done
by its driver (drivers/README.md). This module only puts the steps in order.

Settings (environment):
  ZUUBA_NO_UPDATE    as --no-update (tests set it: a test never pulls a checkout)
  ZUUBA_JOB_WAIT_S   how long to wait for the watcher's run from the job runner
"""

import json
import os
import re
import sys
import time

import codehost
import failover
import profilestore
import workers
from base import env_int, fail, out, sh
from context import Context, load_driver, primary_checkout, shipped
from profilestore import ROOT

# How each row is marked on the terminal as the run goes.
MARK = {"ok": "ok", "changed": "done", "would": "would", "todo": "YOU", "warn": "note", "failed": "FAILED"}
# git's own hooks that Zuuba's guards answer to.
GUARD_HOOKS = ("commit-msg", "pre-push", "post-merge")


def row(what, state, found):
    return {"what": what, "state": state, "found": found}


def git(path, *args):
    return sh(["git", "-C", path] + list(args), check=False)


def head(path):
    p = git(path, "rev-parse", "HEAD")
    return p.stdout.strip() if p.returncode == 0 else None


class Run:
    """One run: what was asked, the drivers, and every row so far."""

    def __init__(self, args):
        self.args, self.check = args, args.check
        self.ctx = self.ai = self.mach = self.checkout = None
        self.rows, self.stopped, self.folder = [], None, None

    def add(self, step, rows, stop_on=("failed",)):
        """Record a step's rows and say each on the terminal. A row in one of
        the `stop_on` states ends the run after this step; with --check
        nothing ends it, so every step gets its say."""
        for r in rows:
            r = {"step": step, "what": r["what"], "state": r["state"], "found": r["found"]}
            self.rows.append(r)
            sys.stderr.write("zuuba up: %-6s %s: %s\n" % (MARK[r["state"]], r["what"], r["found"]))
            sys.stderr.flush()
            if r["state"] in stop_on and not self.check and not self.stopped:
                self.stopped = step


def ask(prompt, hidden=False):
    """A line the user types at this machine's terminal; None when there is no
    terminal to type at. With `hidden` the line is not shown as it is typed."""
    if not sys.stdin.isatty():
        return None
    sys.stderr.write(prompt)
    sys.stderr.flush()
    restore = None
    if hidden:
        try:
            import termios
            fd = sys.stdin.fileno()
            old = termios.tcgetattr(fd)
            quiet = old[:]
            quiet[3] &= ~termios.ECHO
            termios.tcsetattr(fd, termios.TCSADRAIN, quiet)
            restore = (termios, fd, old)
        except Exception:
            restore = None   # no way to hide it on this terminal: it shows as typed, and is still kept nowhere else
    try:
        line = sys.stdin.readline()
    finally:
        if restore:
            restore[0].tcsetattr(restore[1], restore[0].TCSADRAIN, restore[2])
            sys.stderr.write("\n")
    return line.strip()


# --- bringing a checkout up to date ----------------------------------------------

def pull(path, branch, what, check):
    """One row: bring the checkout at `path` up to date with what it follows,
    fast-forward only. With `branch`, that is origin's copy of that branch,
    and only while that branch is the one checked out. Without, it is
    whatever the checkout was cloned to follow: one pinned to a version, or
    following nothing, stays where it is. A pull that cannot be done is never
    an error: the run carries on with what is checked out."""
    open_branch = git(path, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if not open_branch:
        return row(what, "warn", "%s is not a git checkout: not updated" % path)
    if branch is None:
        if open_branch == "HEAD":
            return row(what, "ok", "pinned at %s: not updated" % (head(path) or "?")[:9])
        follows = git(path, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
        if follows.returncode != 0 or "/" not in follows.stdout:
            return row(what, "ok", "its branch %s follows no remote branch: not updated" % open_branch)
        remote, branch = follows.stdout.strip().split("/", 1)
    else:
        remote = "origin"
        if git(path, "remote", "get-url", remote).returncode != 0:
            return row(what, "ok", "has no origin yet: nothing to pull")
        if open_branch != branch:
            if check:
                return row(what, "warn", "has %s open, not %s: would not be pulled" % (open_branch, branch))
            # Fetched all the same: the profile in force is the main branch's copy as last fetched.
            git(path, "fetch", "-q", "--no-tags", remote, branch)
            return row(what, "warn", "has %s open, not %s: fetched, not pulled" % (open_branch, branch))
    if check:
        asked = git(path, "ls-remote", remote, "refs/heads/" + branch)
        if asked.returncode != 0 or not asked.stdout.strip():
            return row(what, "warn", "%s could not be asked whether %s has moved" % (remote, branch))
        tip = asked.stdout.split()[0]
        if tip == head(path) or git(path, "merge-base", "--is-ancestor", tip, "HEAD").returncode == 0:
            return row(what, "ok", "up to date at %s (not pulled: check only)" % (head(path) or "?")[:9])
        return row(what, "would", "%s has moved on (would pull it, fast-forward only)" % branch)
    before = head(path)
    p = git(path, "pull", "--ff-only", "-q", remote, branch)
    if p.returncode != 0:
        why = (p.stderr.strip().splitlines() or ["git gave no reason"])[0][:200]
        return row(what, "warn", "could not be pulled fast-forward (%s); carried on with what is checked out. "
                                 "Another session may be in the middle of an edit: pull later" % why)
    after = head(path)
    if after != before:
        return row(what, "changed", "pulled %s: now at %s" % (branch, (after or "?")[:9]))
    return row(what, "ok", "up to date at %s" % (after or "?")[:9])


def no_update(args):
    return bool(args.no_update or os.environ.get("ZUUBA_NO_UPDATE"))


def update_self(args):
    """Bring Zuuba's own checkout up to date before anything of it is used.
    If that changed it, this very run is started again on the new version, so
    no run is ever half old and half new. Returns the row to report."""
    what = "Zuuba itself"
    if args.updated_from:
        return row(what, "changed", "updated from %s to %s" % (args.updated_from, (head(ROOT) or "?")[:9]))
    if no_update(args):
        return None
    if args.check:
        return pull(ROOT, None, what, True)
    before = head(ROOT)
    result = pull(ROOT, None, what, False)
    after = head(ROOT)
    if before and after and before != after:
        sys.stderr.write("zuuba up: Zuuba itself was updated: starting again on the new version\n")
        sys.stderr.flush()
        os.execv(sys.executable, [sys.executable, os.path.join(ROOT, "engine", "zuuba.py")] + args.argv
                 + ["--updated-from", before[:9]])
    return result


# --- the steps ---------------------------------------------------------------------

def worker_ai_tools(run):
    """Non-primary AI tool drivers configured to run headless workers via job
    overrides, active stages, or the failover chain."""
    if not run.ctx:
        return []
    primary = getattr(run.ai, "NAME", None)
    names = []
    ai_cfg = run.ctx.profile.get("ai_tool") or {}
    for job in (ai_cfg.get("jobs") or {}).values():
        d = job.get("driver") if isinstance(job, dict) else None
        if d and d != primary and d not in names:
            names.append(d)
    for d in run.ctx.stage_drivers():
        if d and d != primary and d not in names:
            names.append(d)
    for d in ai_cfg.get("fallback") or ():
        if d and d != primary and d not in names:
            names.append(d)
    return [(name, run.ctx.driver(name)) for name in names]


def step_tools(run):
    rows = list(run.ai.ready())
    seen = {r["what"] for r in rows}
    if not any(r["state"] in ("failed", "todo") for r in rows):
        for r in run.ai.ensure_worker_ready(run.check):
            if r["what"] not in seen:
                rows.append(r)
                seen.add(r["what"])
    ok, why = codehost.ready(run.checkout)
    rows.append(row("the code host's tool", "ok" if ok else "todo", "installed and signed in" if ok else why))
    run.add("tools", rows, stop_on=("failed", "todo"))
    if run.stopped:
        return
    extra_rows = []
    for name, drv in worker_ai_tools(run):
        for r in _tag_rows(drv.ensure_worker_ready(run.check), name):
            if r["state"] in ("todo", "failed"):
                r = dict(r, state="warn")
            extra_rows.append(r)
    if extra_rows:
        run.add("tools", extra_rows, stop_on=())


def step_updates(run, own):
    if no_update(run.args):
        return
    rows = list(run.ai.update(run.check))
    if own:
        rows.append(own)
    main = run.ctx.main if run.ctx else profilestore.default_branch(run.checkout)
    if main:
        rows.append(pull(run.checkout, main, "the project's checkout", run.check))
    # Nothing here is worth stopping for: the machine runs on what it has.
    run.add("updates", [dict(r, state="warn") if r["state"] == "failed" else r for r in rows], stop_on=())


def step_command(run):
    if run.mach is None:
        run.add("command", [row("this machine", "failed", "Zuuba has no driver for this kind of machine (it ships: %s)"
                                % ", ".join(shipped("machine")))])
        return
    rows = run.mach.put_on_path("zuuba", os.path.join(ROOT, "bin", "zuuba"), run.check)
    run.folder = next((r.get("folder") for r in rows if r.get("folder")), None)
    run.add("command", rows)
    if not run.stopped:
        # The chat channel's driver has certificates of its own to fall back on, so the run goes on without them.
        run.add("command", run.mach.trust_roots(run.check), stop_on=())


def shipped_skills():
    """{name: folder} of every skill Zuuba ships: the manager's, and each playbook."""
    skills = {}
    for group in ("hats", "playbooks"):
        folder = os.path.join(ROOT, group)
        for name in sorted(os.listdir(folder)):
            if os.path.isfile(os.path.join(folder, name, "SKILL.md")):
                skills[name] = os.path.join(folder, name)
    return skills


def extra_ai_tools(run):
    """Additional AI tool drivers whose skills and guard hooks should be kept
    synced on this machine: any driver active in the project (job overrides,
    active stages, `fallback`, `also_install`, or recorded workers), plus any
    other shipped AI tool that is already installed and ready here."""
    cached = getattr(run, "_extra_ai_tools", None)
    if cached is not None:
        return cached
    primary = getattr(run.ai, "NAME", None)
    names = []
    if run.ctx:
        for name in run.ctx.ai_driver_names():
            if name != primary and name not in names:
                names.append(name)
    for name in shipped("ai_tool"):
        if name == primary or name in names:
            continue
        drv = load_driver(name, "ai_tool")
        try:
            status = drv.ready()
        except Exception:
            continue
        if status and status[0].get("state") == "ok":
            names.append(name)
    result = [(name, run.ctx.driver(name) if run.ctx else load_driver(name, "ai_tool")) for name in names]
    run._extra_ai_tools = result
    return result


def _tag_rows(rows, tool_name):
    return [dict(r, what="%s (%s)" % (r["what"], tool_name)) for r in rows]


def _normalize_hook_cmd(command, checkout):
    text = str(command or "").strip()
    if checkout:
        real = os.path.realpath(checkout)
        text = text.replace('"%s"/' % real, "").replace("%s/" % real, "")
    text = re.sub(r'^"?\$\{?[A-Z0-9_]+\}?"?/', "", text)
    text = re.sub(r"^\./", "", text)
    return text.strip()


def _project_slug(run):
    if run.ctx:
        return run.ctx.slug
    return os.path.basename(os.path.realpath(run.checkout)) or "project"


def _all_shipped_ai_drivers(run):
    """Primary driver first, then every other shipped AI tool driver, so
    project-local skills and hooks are discovered whichever tool they live under."""
    primary = getattr(run.ai, "NAME", None)
    drivers = [(primary, run.ai)]
    for name in shipped("ai_tool"):
        if name == primary:
            continue
        drivers.append((name, run.ctx.driver(name) if run.ctx else load_driver(name, "ai_tool")))
    return drivers


def collect_project_skills(run):
    """{name: folder} of project-local skills discovered across every shipped
    AI tool's workspace folder, excluding names Zuuba itself ships."""
    reserved = set(shipped_skills())
    found = {}
    for _name, drv in _all_shipped_ai_drivers(run):
        for skill_name, folder in sorted(drv.project_skills(run.checkout).items()):
            if skill_name not in reserved and skill_name not in found:
                found[skill_name] = folder
    return found


def collect_project_shell_hooks(run):
    """Project-local shell hooks discovered across every shipped AI tool's
    workspace config, deduplicated by normalized script path."""
    found, seen = [], set()
    for _name, drv in _all_shipped_ai_drivers(run):
        for item in drv.project_shell_hooks(run.checkout):
            event = item.get("event")
            cmd = item.get("command")
            if event not in ("PreToolUse", "PostToolUse") or not cmd:
                continue
            key = (event, _normalize_hook_cmd(cmd, run.checkout))
            if key not in seen:
                seen.add(key)
                found.append({"event": event, "command": cmd})
    return found


def step_skills(run):
    rows = list(run.ai.install_skills(shipped_skills(), run.check))
    extras = extra_ai_tools(run)
    for name, drv in extras:
        rows += _tag_rows(drv.install_skills(shipped_skills(), run.check), name)
    proj_skills = collect_project_skills(run)
    slug = _project_slug(run)
    rows += list(run.ai.sync_project_skills(slug, run.checkout, proj_skills, run.check))
    for name, drv in extras:
        rows += _tag_rows(drv.sync_project_skills(slug, run.checkout, proj_skills, run.check), name)
    run.add("skills", rows)


def step_hooks(run):
    rows = list(run.ai.install_hooks(run.check))
    extras = extra_ai_tools(run)
    for name, drv in extras:
        rows += _tag_rows(drv.install_hooks(run.check), name)
    rows.append(git_hooks(run.checkout, run.check))
    proj_hooks = collect_project_shell_hooks(run)
    slug = _project_slug(run)
    rows += list(run.ai.sync_project_hooks(slug, run.checkout, proj_hooks, run.check))
    for name, drv in extras:
        rows += _tag_rows(drv.sync_project_hooks(slug, run.checkout, proj_hooks, run.check), name)
    run.add("hooks", rows)


def git_hooks(checkout, check):
    """Point the project's checkout at the guards git itself runs
    (guards/git-hooks). Worktrees share the setting. A project that keeps
    hooks of its own keeps them: nothing of the project's is ever replaced."""
    what = "git's own hooks"
    ours = os.path.join(ROOT, "guards", "git-hooks")
    current = git(checkout, "config", "--get", "core.hooksPath").stdout.strip()
    if current:
        folder = os.path.realpath(os.path.join(checkout, os.path.expanduser(current)))
        if folder == os.path.realpath(ours):
            return row(what, "ok", "the checkout runs Zuuba's guards (%s)" % ours)
    else:
        common = git(checkout, "rev-parse", "--git-common-dir").stdout.strip()
        folder = os.path.realpath(os.path.join(checkout, common, "hooks"))
    own = sorted(n for n in (os.listdir(folder) if os.path.isdir(folder) else [])
                 if not n.endswith(".sample") and os.path.isfile(os.path.join(folder, n))
                 and os.access(os.path.join(folder, n), os.X_OK))
    if not current and not own:
        if check:
            return row(what, "would", "the checkout does not run Zuuba's guards yet (would point it at %s)" % ours)
        git(checkout, "config", "core.hooksPath", ours)
        return row(what, "changed", "the checkout now runs Zuuba's guards (%s)" % ours)

    def calls_zuuba(name):
        try:
            with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as fh:
                return "zuuba" in fh.read()
        except OSError:
            return False
    missing = [n for n in GUARD_HOOKS if not calls_zuuba(n)]
    if not missing:
        return row(what, "ok", "the project's own hooks (%s) call Zuuba's guards" % folder)
    return row(what, "todo", "the project keeps git hooks of its own in %s, and they were left as they are. Have its "
                             "%s call the one of the same name in %s" % (folder, ", ".join(missing), ours))


def clean_name(name):
    return re.sub(r"[^a-z0-9-]", "-", name.lower()) if name else None


def refusal(e):
    """A machine that may not join as asked: the user's to put right when it is how the command was typed."""
    return row("this machine", "todo" if e.code == 2 else "failed", str(e))


def step_machine(run):
    ctx, wanted = run.ctx, clean_name(run.args.name)
    names, known = failover.machine_names(ctx), ctx.machine.get("name")
    watch, takeover = ctx.profile["machines"]["watch_minutes"], ctx.profile["machines"]["takeover_minutes"]
    if run.check:
        name = wanted or known
        if not name:
            rows = [row("this machine", "todo", "not one of the project's machines yet: run this with --name, one of "
                                                "%s" % ", ".join(names))]
        elif name not in names:
            rows = [row("this machine", "todo", "%s is not in the profile's machines list (%s)" % (name, ", ".join(names)))]
        elif known and known != name:
            rows = [row("this machine", "todo", "already installed as %s; use rename to change that" % known)]
        elif known:
            rows = [row("this machine", "ok", "is %s" % known)]
        else:
            rows = [row("this machine", "would", "would be recorded as %s" % name)]
        if run.mach:
            job = run.mach.job_status(ctx.watch_job)
            if not job["installed"]:
                rows.append(row("the watcher", "would", "not installed (would run every %d minutes)" % watch))
            elif job["loaded"] is False:
                rows.append(row("the watcher", "would", "installed but not loaded (would load it again)"))
            else:
                rows.append(row("the watcher", "ok", "installed: runs every %d minutes" % watch))
        run.add("machine", rows)
        return
    try:
        answer = failover.join(ctx, wanted, run.folder)
    except failover.Refused as e:
        run.add("machine", [refusal(e)], stop_on=("failed", "todo"))
        return
    role = "the machine in charge" if answer["role"] == "main" else "a machine that stands by"
    run.add("machine", [
        row("this machine", "ok" if known else "changed", "is %s, %s" % (answer["machine"], role)),
        row("the watcher", "ok", "installed: every %d minutes it keeps Zuuba up here, or stands by and takes over "
                                 "after %d minutes of silence" % (watch, takeover))])


def step_other_machines(run):
    if len(run.ctx.profile["machines"]["list"]) > 1:
        run.add("machines", run.ai.link_machines(run.check))


def step_chat(run):
    ctx = run.ctx
    try:
        bridge = ctx.ai.channel(ctx.channel)
        rows = []
        for need in bridge.get("needs") or []:
            rows += run.mach.install_program(need["program"], need.get("packages"), run.check)
        rows += ctx.ai.prepare_channel(ctx.channel, run.check)
    except RuntimeError as e:
        run.add("chat", [row("the chat bridge", "failed", str(e))])
        return
    run.add("chat", rows, stop_on=("failed", "todo"))
    if run.stopped:
        return
    what, folder = "the chat channel's secret", bridge["state_dir"]
    status = ctx.chat.secret_status(folder)
    if status["ok"]:
        found = ("the channel answers as %s" % status["account"]) if status["account"] else "a secret is saved"
        run.add("chat", [row(what, "ok", found)])
        return
    if status["ok"] is None:
        run.add("chat", [row(what, "warn", status["problem"])])
        return
    if run.check:
        run.add("chat", [row(what, "would", "%s (would ask for one at this terminal)" % status["problem"])])
        return
    typed = ask("\n  %s\n  %s\n  Type or paste it here (it is not shown): "
                % (status["problem"].capitalize() + ".", ctx.chat.instructions(folder)["secret"]), hidden=True)
    if typed is None:
        run.add("chat", [row(what, "todo", "%s. A secret is only ever typed at the machine: run this again in a "
                                           "terminal there" % status["problem"])], stop_on=("todo",))
        return
    try:
        ctx.chat.save_secret(typed, folder)
    except ValueError as e:
        run.add("chat", [row(what, "failed", "nothing was saved: %s" % e)])
        return
    status = ctx.chat.secret_status(folder)
    if status["ok"] is False:
        run.add("chat", [row(what, "failed", "%s. Get the right one, then run this again" % status["problem"])])
    else:
        run.add("chat", [row(what, "changed", "saved where the bridge keeps it and nowhere else%s"
                             % ("; the channel answers as %s" % status["account"] if status["account"] else ""))])


def step_restart(run):
    ctx, what = run.ctx, "the Zuuba session"
    if run.check:
        found = failover.restart_plan(ctx)["message"] if ctx.name else "would start what this machine should run"
        run.add("restart", [row(what, "ok", found + " (check only)")])
        return
    try:
        answer = failover.restart(ctx)
    except RuntimeError as e:
        run.add("restart", [row(what, "failed", str(e))])
        return
    state = "changed" if answer["restarted"] else ("ok" if answer["ok"] else "failed")
    run.add("restart", [row(what, state, answer["message"])])


def lines(path):
    try:
        with open(path) as fh:
            return fh.readlines()
    except OSError:
        return []


def step_watcher(run):
    """Run the watcher once the way the background job runner runs it, and
    wait for what it did. That proves the job is loaded, and that git, the
    code host's tool and the AI tool all work from the job runner's own
    surroundings, which are not this shell's."""
    ctx, what, log = run.ctx, "the watcher, from the job runner", run.ctx.path("watch.log")
    if run.check:
        return
    before = len(lines(log))
    asked = ctx.mach.run_job(ctx.watch_job)
    if asked["asked"] is None:
        run.add("watcher", [row(what, "warn", "not run from the background job runner: loading jobs is switched off "
                                              "here")])
        return
    wait_s, again = env_int("ZUUBA_JOB_WAIT_S", 60), True
    deadline = time.monotonic() + wait_s
    entry = None
    while time.monotonic() < deadline:
        now = lines(log)
        if len(now) > before:
            try:
                entry = json.loads(now[-1])
            except ValueError:
                entry = {}
            if entry.get("action") == "busy" and again:
                # The manager's own wake can hold the watch lock for a moment: once more.
                again, before, entry = False, len(now), None
                time.sleep(min(3, wait_s))
                ctx.mach.run_job(ctx.watch_job)
                continue
            break
        time.sleep(0.5)
    if entry is None:
        run.add("watcher", [row(what, "failed", "it did not run within %d seconds%s; see %s"
                                % (wait_s, " (%s)" % asked["error"] if asked["error"] else "", ctx.path("watch.out")))])
        return
    action, start = entry.get("action"), entry.get("start") or {}
    if not entry.get("ok"):
        found = ("failed", entry.get("error") or "it could not read the lease")
    elif action in ("take", "start+renew", "renew"):
        if start and not start.get("ok") and not start.get("already_running"):
            found = ("failed", start.get("error") or "the manager did not start")
        else:
            found = ("ok", "it runs there; Zuuba runs on this machine")
    elif action in ("stand-by", "stop"):
        found = ("ok", "it runs there; Zuuba runs on %s and this machine stands by" % entry.get("holder"))
    elif action == "wait":
        found = ("ok", "it runs there; no machine runs Zuuba yet: bring it up on the machine in charge (%s) first"
                 % ctx.profile["machines"]["in_charge"])
    elif action == "paused":
        found = ("ok", "it runs there; Zuuba is paused on every machine")
    elif action in ("lapse", "twin"):
        found = ("failed", "Zuuba cannot run on this machine: %s" % (start.get("error") or entry.get("note") or action))
    else:
        found = ("warn", "it ran, and said: %s" % action)
    run.add("watcher", [row(what, found[0], found[1])])


def step_pairing(run):
    """Pairing is the user typing, at this machine, the code the channel sent
    their phone. It is done where the manager runs, because the manager's
    bridge is what answers the phone with a code."""
    ctx, what = run.ctx, "your phone"
    folder = ctx.chat_dir
    if ctx.chat.owner(folder):
        run.add("pairing", [row(what, "ok", "paired: only the people you approved can message Zuuba")])
        return
    if not ctx.name or not workers.live_session(ctx, ctx.manager):
        run.add("pairing", [row(what, "ok", "not paired on this machine, which does not run the manager now. If it "
                                            "takes over, it lets through the one user the lease names")])
        return
    if run.check:
        run.add("pairing", [row(what, "would", "not paired yet (would ask here for the code the channel sends you)")])
        return
    how = ctx.chat.instructions(folder, ctx.chat.secret_status(folder).get("account"))["pair"]
    later = "not paired yet. %s Then, at this machine: zuuba pair <code>" % how
    prompt = "\n  %s\n  Type the code here: " % how
    for _attempt in range(3):
        code, prompt = ask(prompt), "  Type the code here: "
        if code is None:
            break   # no terminal to type at
        if not code:
            continue
        try:
            answer = ctx.chat.pair(code, folder)
        except ValueError as e:
            answer = {"paired": False, "error": str(e)}
        if answer.get("paired"):
            run.add("pairing", [row(what, "changed", "paired: only you can message Zuuba now. Send it \"status\"")])
            return
        sys.stderr.write("  %s\n" % (answer.get("error") or "that code was not accepted"))
    run.add("pairing", [row(what, "todo", later)])


# --- the run -----------------------------------------------------------------------

def find(run):
    """The project, its profile if it has one, and the drivers. Returns the
    row that says why the profile is not usable, or None."""
    args, problem = run.args, None
    try:
        run.ctx = Context(args.checkout, args.project, need_machine=False, leave_no_trace=run.check)
        run.checkout = run.ctx.checkout
    except RuntimeError as e:
        checkout = os.path.realpath(args.checkout) if args.checkout else primary_checkout(os.getcwd())
        if not checkout:
            fail("run this inside the project's checkout", 2)
        run.checkout = checkout
        if not str(e).startswith("no profile"):
            problem = row("the profile" if "profile" in str(e) else "this machine", "failed", str(e))
    ctx = run.ctx
    if ctx:
        if args.tool and args.tool != ctx.profile["ai_tool"]["driver"]:
            fail("the profile says this project's AI tool is %s; --tool is only for before there is a profile"
                 % ctx.profile["ai_tool"]["driver"], 2)
        run.ai = ctx.ai
    else:
        tools = shipped("ai_tool")
        tool = args.tool
        if not tool:
            if len(tools) == 1:
                tool = tools[0]
            else:
                installed = [t for t in tools if (load_driver(t, "ai_tool").ready() or [{}])[0].get("state") == "ok"]
                if len(installed) == 1:
                    tool = installed[0]
        if tool not in tools:
            fail("say which AI tool this machine uses: --tool, one of %s" % ", ".join(tools), 2)
        run.ai = load_driver(tool, "ai_tool")
    # The machine's driver: the profile's for this machine once it says which
    # machine this is; until then, the shipped one that says this machine is its kind.
    name = clean_name(args.name) or (ctx.machine.get("name") if ctx else None)
    entry = next((m for m in ctx.profile["machines"]["list"] if m["name"] == name), None) if ctx else None
    if entry:
        mach = load_driver(entry["type"], "machine")
        if not mach.this_machine():
            problem = problem or row("this machine", "failed", "the profile says %s is a machine of the kind %s, and "
                                     "this machine is not one" % (name, entry["type"]))
        else:
            run.mach = mach
    if run.mach is None:
        run.mach = next((d for d in (load_driver(k, "machine") for k in shipped("machine")) if d.this_machine()), None)
    return problem


def cmd_up(args):
    own = update_self(args)   # first: it may start this run again on a newer Zuuba
    run = Run(args)
    problem = find(run)
    steps = [step_tools, lambda r: step_updates(r, own), step_command, step_skills, step_hooks]
    whole = run.ctx is not None and problem is None
    if whole:
        steps += [step_machine, step_other_machines, step_chat, step_restart, step_watcher, step_pairing]
    if whole and not run.check:
        # Which machine this is comes first: a name the profile does not have
        # must stop the run before anything on the machine is changed.
        try:
            failover.which_machine(run.ctx, run.args.name)
        except failover.Refused as e:
            run.add("machine", [refusal(e)], stop_on=("failed", "todo"))
    for step in steps:
        if run.stopped:
            break
        step(run)
    if problem:
        run.add("profile", [problem])
    rows = run.rows
    ctx = run.ctx
    following = [r["found"] for r in rows if r["state"] == "todo"]
    if run.ctx is None and problem is None and not run.stopped:
        following.append("This project has no profile yet (%s). Open your AI tool in the project and ask it to set "
                         "the project up with Zuuba: the playbook is named setup. When the profile has landed on the "
                         "main branch, run this again with --name." % profilestore.PATH)
    manager = whole and not run.check and ctx.name and workers.live_session(ctx, ctx.manager)
    answer = {"ok": not any(r["state"] == "failed" for r in rows) and not run.stopped,
              "check": bool(run.check),
              # Everything a machine needs is in place, and nothing is left for the user or for a real run.
              "ready": whole and not run.stopped and all(r["state"] in ("ok", "changed", "warn") for r in rows),
              "project": ctx.slug if ctx else None, "machine": ctx.name if ctx else None,
              "stopped_at": run.stopped, "steps": rows, "next": following,
              "attach": ctx.ai.watch_hint(ctx.manager) if manager else None}
    out(ctx.answer(answer) if ctx else answer)
    if not answer["ok"]:
        raise SystemExit(1)
