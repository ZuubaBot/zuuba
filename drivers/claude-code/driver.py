"""claude-code: the AI tool driver for Claude Code.

Everything Zuuba knows about Claude Code is in this file: how its
command-line tool starts, lists, resumes and stops background sessions, where
it keeps transcripts and what a row in one looks like, what its tokens cost
relative to each other, how its chat plugins are switched on, and what a
machine needs before a session there can be Zuuba's (skills, hooks, the chat
plugin, messages between machines). The engine calls the functions listed in
drivers/README.md and nothing else.

Settings (environment):
  ZUUBA_CLAUDE        the claude binary (default: Claude Code's app bundle when
                      it holds the same binary as claude on PATH, else claude
                      on PATH)
  ZUUBA_TRANSCRIPTS   where transcripts are (default ~/.claude/projects)
  TELEGRAM_STATE_DIR  the Telegram plugin's own setting for its state folder
  CLAUDE_CONFIG_DIR   Claude Code's own setting for where its settings and the
                      user's skills are (default ~/.claude)
"""

import datetime as dt
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile

NAME = "claude-code"

# Claude Code's own app bundle on macOS: the installed binary, hard-linked into
# a bundle named "Claude Code". `claude` on PATH is a symlink to a file named
# for its version, and macOS names an unbundled program by its file name, so a
# session asking to control the machine showed up as a version number. Started
# from the bundle, the background daemon and every session it hosts run from
# it, and the prompt says "Claude Code". The daemon is shared: sessions take
# the path of whichever call started it, so this holds once Zuuba's calls start
# the daemon.
APP_BIN = "~/.local/share/claude/ClaudeCode.app/Contents/MacOS/claude"

ENDED = ("exited", "stopped", "done")

# The chat channels this tool can bridge into a session, as its plugins.
CHANNEL_PLUGINS = {"telegram": "telegram@claude-plugins-official"}
# Where a plugin's marketplace is fetched from. Claude Code adds the official
# one by itself the first time a person opens a session; a machine where nobody
# has yet needs it added before the plugin can be installed.
MARKETPLACES = {"claude-plugins-official": "anthropics/claude-plugins-official"}
# What a channel's plugin needs on the machine to run at all: the program, and
# the package that provides it in each package manager a machine driver may use.
CHANNEL_NEEDS = {"telegram": [{"program": "bun", "packages": {"homebrew": "oven-sh/bun/bun"}}]}
# The files Claude Code reads first in a project, in the order it looks:
# AGENTS.md only when there is no CLAUDE.md. Setup proposes the first one it
# finds as the project's instructions.
INSTRUCTION_FILES = ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md")

# The model for each kind of job that setup proposes for this tool: the ones
# Zuuba was built with. A project's profile holds its own answers. One model
# builds, whatever the size; a hard task gets more effort on it, so raising a
# task's size after a failure changes what the retry runs on.
DEFAULT_JOBS = {
    "manager": {"model": "opus", "effort": "medium"},
    "plan": {"model": "opus", "effort": "xhigh"},
    "build": {"model": "opus", "effort": "high"},
    "build_hard": {"model": "opus", "effort": "xhigh"},
    "review": {"model": "opus", "effort": "xhigh"},
    "procedure": {"model": "sonnet", "effort": "high"},
    "log_reading": {"model": "haiku", "effort": "medium"},
    "relay": {"model": "sonnet", "effort": "medium"},
    "research": {"model": "opus", "effort": "high"},
}

# The names this tool takes for a model and for an effort, for a user who
# changes a job's at setup. Read from its documentation on 2026-12-07.
MODELS = ("fable", "opus", "sonnet", "haiku")
# `max` is left out by the founder's decision of 2026-12-08: Zuuba never offers it.
EFFORTS = ("low", "medium", "high", "xhigh")

# How this tool starts each of Zuuba's own playbooks.
PLAYBOOK_PROMPTS = {"manager": "/zuuba run", "relay": "/zuuba relay"}

# Official documentation sources checked when refreshing models, flags and guides.
SOURCES = {
    "models": "https://code.claude.com/docs/en/model-config.md",
    "cli": "https://code.claude.com/docs/en/cli-reference.md",
    "hooks": "https://code.claude.com/docs/en/hooks.md",
    "changelog": "https://code.claude.com/docs/en/changelog.md",
}


def binary():
    override = os.environ.get("ZUUBA_CLAUDE")
    if override:
        return override
    app = os.path.expanduser(APP_BIN)
    on_path = shutil.which("claude")
    # Only while the bundle holds the very binary `claude` resolves to: one an
    # update has not relinked yet would run the old version.
    try:
        if on_path and os.path.samefile(app, on_path):
            return app
    except OSError:
        pass
    return "claude"


def _run(args, cwd=None):
    return subprocess.run([binary()] + args, cwd=cwd, capture_output=True, text=True)


# --- sessions -------------------------------------------------------------------

def sessions():
    """Every session the tool lists on this machine, in the engine's terms."""
    p = _run(["agents", "--json"])
    if p.returncode != 0:
        raise RuntimeError("claude agents --json failed: %s" % p.stderr.strip()[:300])
    try:
        rows = json.loads(p.stdout or "[]")
    except ValueError:
        raise RuntimeError("claude agents --json printed something that is not JSON")
    found = []
    for s in rows if isinstance(rows, list) else []:
        if s.get("status") in ENDED:
            state = "ended"
        elif s.get("waitingFor") or s.get("status") == "waiting":
            state = "waiting"
        elif s.get("status") == "idle":
            state = "idle"
        else:
            state = "working"
        found.append({"name": str(s.get("name") or ""), "session_id": s.get("sessionId"), "short_id": s.get("id"),
                      "state": state, "waiting_for": s.get("waitingFor"), "cwd": s.get("cwd"),
                      "started_at": s.get("startedAt"), "pid": s.get("pid"), "kind": s.get("kind")})
    return found


def start(name, prompt, cwd, model, effort=None, channel=None, advisor=None):
    """Start a background session. `channel` bridges a chat channel into it;
    `advisor` is a stronger model the session may consult."""
    cmd = ["--bg", "--name", name, "--permission-mode", "auto", "--model", model]
    if effort:
        cmd += ["--effort", effort]
    if advisor:
        # For this one session, not saved. A session that cannot attach its
        # advisor starts without it rather than failing.
        cmd += ["--advisor", advisor]
    if channel:
        plugin = CHANNEL_PLUGINS[channel]
        # The plugin is installed but switched OFF in user settings: enabled, its
        # bridge would start in every session and they would all poll the one
        # bot, stealing each other's messages. Only this session switches it on.
        cmd += ["--settings", json.dumps({"enabledPlugins": {plugin: True}}), "--channels", "plugin:" + plugin]
    # `--channels` takes any number of values, so without `--` it swallows the
    # prompt and the session starts idle with nothing to do.
    cmd += ["--", prompt]
    p = _run(cmd, cwd)
    m = re.search(r"backgrounded\s*·\s*([0-9a-f]+)", p.stdout or "")
    return {"ok": p.returncode == 0,
            "error": None if p.returncode == 0 else "claude --bg failed: " + (p.stderr or p.stdout).strip()[:400],
            "output": (p.stdout or p.stderr).strip()[:300],
            "short_id": m.group(1) if m else None}


def resume(session_id, name, message, cwd, model=None, effort=None, advisor=None):
    """Continue a session whose process has stopped, with `message` as its
    next prompt. A live session has an inbox of its own and is not resumed.
    `model`, `effort` and `advisor` are the ones it was started with: the tool
    keeps a resumed session's model, but says nothing of its effort."""
    cmd = ["--bg", "--resume", session_id, "--name", name, "--permission-mode", "auto"]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    if advisor:
        cmd += ["--advisor", advisor]
    p = _run(cmd + ["--", message], cwd)
    return {"ok": p.returncode == 0,
            "error": None if p.returncode == 0 else "claude --bg --resume failed: " + (p.stderr or p.stdout).strip()[:400]}


def stop(target):
    """Stop a session by name, short id or session id. True when the tool
    said it stopped; the caller checks the list to be sure."""
    return _run(["stop", target]).returncode == 0


def evaluate(prompt, cwd, model=None, effort=None, timeout=45):
    """Run one read-only, tool-free evaluation prompt and return {"ok", "text", "error", "quota"}.
    No MCP servers: a hook waits on this, and they add start-up time and tokens."""
    cmd = [binary(), "-p", "--output-format", "json", "--no-session-persistence", "--tools", "", "--strict-mcp-config"]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    cmd += ["--", prompt]
    env = dict(os.environ, ZUUBA_IN_EVAL="1")
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "text": None, "error": str(e), "quota": False}
    raw_out = (p.stdout or "").strip()
    raw_err = (p.stderr or "").strip()
    if p.returncode != 0:
        err = (raw_err or raw_out or ("exit %d" % p.returncode))[:400]
        return {"ok": False, "text": None, "error": err, "quota": is_quota_error(err)}
    text = raw_out
    if raw_out:
        try:
            data = json.loads(raw_out)
            if isinstance(data, dict):
                if data.get("is_error"):
                    err = str(data.get("result") or data.get("error") or "evaluation error")[:400]
                    return {"ok": False, "text": None, "error": err, "quota": is_quota_error(err)}
                if isinstance(data.get("result"), str):
                    text = data["result"]
        except ValueError:
            pass
    if not text:
        return {"ok": False, "text": None, "error": "empty evaluation response", "quota": False}
    if is_quota_error(text) and len(text) < 300:
        return {"ok": False, "text": None, "error": text[:400], "quota": True}
    return {"ok": True, "text": text, "error": None, "quota": False}


PROBE_PROMPT = "Reply with exactly OK."


def _epoch_iso(value):
    """An epoch in seconds or milliseconds as an ISO UTC time, else None."""
    if isinstance(value, str) and value.isdigit():
        value = int(value)
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
        return None
    sec = value / 1000.0 if value > 10_000_000_000 else float(value)
    try:
        return dt.datetime.fromtimestamp(sec, dt.timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _probe_reset(rows, text):
    """When the refused probe says its limit resets: a rate-limit block in any
    printed row, else a trailing `|<epoch>` on the error text."""
    for row in rows:
        params = row.get("apiErrorParams")
        for source in (row.get("rate_limit_info"), row.get("quotaLimits"),
                       params.get("rate_limit_info") if isinstance(params, dict) else None):
            if isinstance(source, dict):
                found = _epoch_iso(source.get("resetsAt"))
                if found:
                    return found
    m = re.search(r"\|\s*(\d{10,13})\s*$", str(text or ""))
    return _epoch_iso(int(m.group(1))) if m else None


def probe(model=None, effort=None, timeout=60):
    """Is the tool answering on `model` right now? One minimal, tool-free,
    unsaved turn at low effort, outside any project, so it costs a few tokens
    and a refusal costs none. {"ok", "quota", "error", "resets_at"}."""
    # No MCP servers: they cost tokens and start-up time, and a slow one would fail the probe.
    cmd = [binary(), "-p", "--output-format", "json", "--no-session-persistence", "--tools", "", "--strict-mcp-config"]
    if model:
        cmd += ["--model", model]
    cmd += ["--effort", effort or "low", "--", PROBE_PROMPT]
    env = dict(os.environ, ZUUBA_IN_EVAL="1")
    try:
        p = subprocess.run(cmd, cwd=tempfile.gettempdir(), env=env, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "quota": False, "error": str(e)[:400], "resets_at": None}
    raw_out, raw_err = (p.stdout or "").strip(), (p.stderr or "").strip()
    rows = []
    try:
        whole = json.loads(raw_out) if raw_out else None
    except ValueError:
        whole = None
    for chunk in ([whole] if whole is not None else raw_out.splitlines()):
        try:
            row = json.loads(chunk) if isinstance(chunk, str) else chunk
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    result = next((r for r in rows if "result" in r or "is_error" in r), None)
    text = result.get("result") if result and isinstance(result.get("result"), str) else None
    if p.returncode != 0 or (result and result.get("is_error")):
        err = (text or raw_err or raw_out or ("exit %d" % p.returncode))[:400]
    elif not text:
        err = "empty probe response"
    elif is_quota_error(text) and len(text) < 300:
        err = text[:400]
    else:
        return {"ok": True, "quota": False, "error": None, "resets_at": None}
    limited = any(isinstance(r.get("rate_limit_info"), dict) and r["rate_limit_info"].get("status") == "rejected"
                  for r in rows)
    quota = limited or is_quota_error(err)
    return {"ok": False, "quota": quota, "error": err, "resets_at": _probe_reset(rows, err) if quota else None}


def playbook_prompt(role):
    return PLAYBOOK_PROMPTS[role]


def watch_hint(name):
    """What a person types to see a session."""
    return "claude attach %s" % name


QUOTA_RE = re.compile(
    r"rate[\s_-]*limit|usage[\s_-]*limit|5-hour limit|weekly limit|hit your limit|quota[\s_-]*exceeded|"
    r"too many requests|\b429\b|overloaded_error|out of extra usage|credit balance is too low",
    re.I,
)


def is_quota_error(text):
    """Whether an error or final message indicates rate-limit or quota exhaustion."""
    return bool(text and QUOTA_RE.search(str(text)))


def channel(name):
    """Where this tool's bridge for a chat channel keeps its state, and what
    the bridge needs on the machine to run."""
    if name not in CHANNEL_PLUGINS:
        raise RuntimeError("Claude Code has no bridge for the %s channel" % name)
    return {"plugin": CHANNEL_PLUGINS[name], "needs": CHANNEL_NEEDS.get(name, []),
            "state_dir": os.environ.get("TELEGRAM_STATE_DIR") or os.path.expanduser("~/.claude/channels/" + name)}


# --- what a machine needs before a session there can be Zuuba's -----------------
#
# Each function answers with rows, {"what", "state", "found"}, one for each
# thing it looked at. `state` is one of:
#   ok       in place already
#   changed  put in place now
#   would    not in place; a run that may change things would put it in place
#   todo     not in place, and only the user can do it
#   warn     not in place, and the machine works without it
#   failed   tried, and it did not work
# With `check` nothing is changed: what is missing comes back as "would".

HERE = os.path.dirname(os.path.realpath(__file__))
ZUUBA_ROOT = os.path.dirname(os.path.dirname(HERE))
# A hook of Zuuba's in a settings file, wherever Zuuba was checked out when it was wired.
OUR_HOOK = re.compile(r"/drivers/claude-code/hooks/[a-z_]+\.py")


def _row(what, state, found):
    return {"what": what, "state": state, "found": found}


def _config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")


def _settings():
    """(path, data) of the user's own settings file; data is {} when there is
    none yet and None when the file is not valid JSON, which is never written
    over."""
    path = os.path.join(_config_dir(), "settings.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError:
        return path, {}
    except ValueError:
        return path, None
    return path, data if isinstance(data, dict) else None


def _save_settings(path, data):
    """Whole or not at all, keeping every setting that is not Zuuba's as it was."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.zuuba-%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    if os.path.exists(path):
        shutil.copymode(path, tmp)
    os.replace(tmp, path)


def _last_line(p):
    lines = [line.strip() for line in ((p.stdout or "") + "\n" + (p.stderr or "")).splitlines() if line.strip()]
    return lines[-1][:200] if lines else "it said nothing"


def ready():
    """Is Claude Code installed, and signed in?"""
    try:
        version = _run(["--version"])
    except OSError:
        return [_row("the AI tool", "todo", "Claude Code is not installed (no claude on PATH): install it, then run "
                                            "this again")]
    if version.returncode != 0:
        return [_row("the AI tool", "failed", "Claude Code is installed but will not start: " + _last_line(version))]
    # Exits 0 when signed in and 1 when not.
    if _run(["auth", "status"]).returncode != 0:
        return [_row("the AI tool", "todo", "Claude Code %s is not signed in: run claude auth login, then run this "
                                            "again" % version.stdout.strip())]
    return [_row("the AI tool", "ok", "Claude Code %s, signed in" % version.stdout.strip())]


def ensure_worker_ready(check=False):
    return ready()


def update(check=False):
    """Bring Claude Code to its latest version. A session started afterwards
    runs it; the ones already running keep the version they started on."""
    what = "the AI tool's version"
    if check:
        return [_row(what, "ok", "Claude Code %s (not updated: check only)" % _run(["--version"]).stdout.strip())]
    p = _run(["update"])
    if p.returncode != 0:
        return [_row(what, "warn", "Claude Code did not update (%s); carried on with the version installed"
                     % _last_line(p))]
    return [_row(what, "ok", _last_line(p))]


def install_skills(skills, check=False):
    """Make each of Zuuba's skills ({name: folder}) one this tool offers on
    this machine: a link in the user's own skills folder, pointing into
    Zuuba's checkout, so a session in any project and any worktree finds it
    and an update of Zuuba reaches it at once.

    Only a link is ever made, moved or removed, and only one that points into
    a checkout of Zuuba. A skill of the user's own by the same name is left
    alone and reported."""
    folder = os.path.join(_config_dir(), "skills")
    rows, linked, made, taken = [], 0, [], []
    for name, source in sorted(skills.items()):
        link, source = os.path.join(folder, name), os.path.realpath(source)
        if os.path.islink(link):
            target = os.path.realpath(link)
            if target == source:
                linked += 1
                continue
            # A link into another checkout of Zuuba (it moved) is ours to repoint.
            if not re.search(r"/(hats|playbooks)/%s$" % re.escape(name), target):
                taken.append(name)
                continue
        elif os.path.lexists(link):
            taken.append(name)
            continue
        made.append(name)
        if not check:
            os.makedirs(folder, exist_ok=True)
            if os.path.islink(link):
                os.unlink(link)
            os.symlink(source, link)
    # A link of ours to a skill Zuuba no longer ships would offer a skill that is gone.
    stale = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        link = os.path.join(folder, name)
        if name not in skills and os.path.islink(link) and \
                os.path.realpath(link).startswith((os.path.join(ZUUBA_ROOT, "hats") + os.sep,
                                                   os.path.join(ZUUBA_ROOT, "playbooks") + os.sep)):
            stale.append(name)
            if not check:
                os.unlink(link)
    what = "the manager's skill and the playbooks"
    if made or stale:
        said = ", ".join(x for x in ("%s %d in %s" % ("would link" if check else "linked", len(made), folder) if made else "",
                                     "%s %d that Zuuba no longer ships (%s)"
                                     % ("would remove" if check else "removed", len(stale), ", ".join(stale))
                                     if stale else "") if x)
        rows.append(_row(what, "would" if check else "changed", "%s; %d were in place" % (said, linked)))
    else:
        rows.append(_row(what, "ok", "%d linked in %s" % (linked, folder)))
    if taken:
        rows.append(_row("skills by the same name", "todo",
                         "%s already holds a skill of your own named %s: Zuuba's was not linked. Rename yours, or "
                         "remove it, then run this again" % (folder, ", ".join(taken))))
    return rows


def install_hooks(check=False):
    """Wire the hooks beside this driver (hooks/README.md) into the user's own
    settings file, with the path of this checkout filled in. Every hook that
    is not Zuuba's stays exactly as it was; a hook of Zuuba's wired from
    another checkout is replaced."""
    what = "the AI tool's hooks"
    with open(os.path.join(HERE, "hooks", "settings.json"), encoding="utf-8") as fh:
        wanted = json.load(fh)["hooks"]
    for groups in wanted.values():
        for group in groups:
            for hook in group["hooks"]:
                hook["command"] = hook["command"].replace("/path/to/zuuba", ZUUBA_ROOT)
    path, settings = _settings()
    if settings is None:
        return [_row(what, "failed", "%s is not valid JSON; left alone. Mend it, then run this again" % path)]
    have = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
    wired = {(event, group.get("matcher"), hook.get("command"), json.dumps(hook, sort_keys=True))
             for event, groups in have.items() if isinstance(groups, list)
             for group in groups if isinstance(group, dict)
             for hook in group.get("hooks") or [] if isinstance(hook, dict)}
    needed = {(event, group.get("matcher"), hook["command"], json.dumps(hook, sort_keys=True))
              for event, groups in wanted.items() for group in groups for hook in group["hooks"]}
    stale = {item for item in wired if item[2] and OUR_HOOK.search(item[2])} - needed
    if needed <= wired and not stale:
        return [_row(what, "ok", "wired in %s" % path)]
    if check:
        return [_row(what, "would", "not wired in %s (would update %d and leave every other hook as it is)"
                     % (path, len(needed - wired)))]
    merged = {}
    for event, groups in have.items():
        if not isinstance(groups, list):
            merged[event] = groups
            continue
        kept = []
        for group in groups:
            if isinstance(group, dict) and isinstance(group.get("hooks"), list):
                hooks = [h for h in group["hooks"]
                         if not (isinstance(h, dict) and OUR_HOOK.search(str(h.get("command") or "")))]
                if not hooks and group["hooks"]:
                    continue   # a group that held only Zuuba's hooks
                group = dict(group, hooks=hooks)
            kept.append(group)
        if kept or not groups:
            merged[event] = kept
    for event, groups in wanted.items():
        merged[event] = list(merged.get(event) or []) + groups
    settings["hooks"] = merged
    _save_settings(path, settings)
    return [_row(what, "changed", "wired in %s (every other hook left as it was)" % path)]


def _matches_tool(matcher, tool_name):
    if matcher in (None, "", "*"):
        return True
    try:
        return bool(re.fullmatch(str(matcher), tool_name))
    except re.error:
        return str(matcher) == tool_name


def project_skills(checkout):
    """Project-local skills stored in Claude Code's native `.claude/skills/`."""
    found = {}
    folder = os.path.join(checkout, ".claude", "skills")
    if not os.path.isdir(folder):
        return found
    for name in sorted(os.listdir(folder)):
        if name.startswith("."):
            continue
        skill_dir = os.path.join(folder, name)
        if os.path.isfile(os.path.join(skill_dir, "SKILL.md")):
            found[name] = os.path.realpath(skill_dir)
    return found


def project_shell_hooks(checkout):
    """Shell-command (`Bash`) hooks declared in `<checkout>/.claude/settings.json`."""
    found, seen = [], set()
    path = os.path.join(checkout, ".claude", "settings.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return found
    hooks = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(hooks, dict):
        return found
    for event in ("PreToolUse", "PostToolUse"):
        groups = hooks.get(event)
        if not isinstance(groups, list):
            continue
        for group in groups:
            if not isinstance(group, dict) or not _matches_tool(group.get("matcher"), "Bash"):
                continue
            for hook in group.get("hooks") or []:
                if not isinstance(hook, dict) or hook.get("type", "command") != "command":
                    continue
                cmd = hook.get("command")
                if not isinstance(cmd, str) or not cmd.strip() or OUR_HOOK.search(cmd):
                    continue
                key = (event, cmd)
                if key not in seen:
                    seen.add(key)
                    found.append({"event": event, "command": cmd})
    return found


def sync_project_skills(slug, checkout, skills, check=False):
    """Symlink non-native project-local skills into `$CLAUDE_CONFIG_DIR/skills/`,
    pruning only stale symlinks pointing into `checkout`."""
    native = project_skills(checkout)
    wanted = {name: os.path.realpath(src) for name, src in sorted(skills.items()) if name not in native}
    folder = os.path.join(_config_dir(), "skills")
    prefix = os.path.realpath(checkout) + os.sep
    stale = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        link = os.path.join(folder, name)
        if name not in wanted and os.path.islink(link) and os.path.realpath(link).startswith(prefix):
            stale.append(name)
    if not wanted and not stale:
        return []
    linked, made, taken = 0, [], []
    for name, source in wanted.items():
        link = os.path.join(folder, name)
        if os.path.islink(link):
            target = os.path.realpath(link)
            if target == source:
                linked += 1
                continue
            if not target.startswith(prefix):
                taken.append(name)
                continue
        elif os.path.lexists(link):
            taken.append(name)
            continue
        made.append(name)
        if not check:
            os.makedirs(folder, exist_ok=True)
            if os.path.islink(link):
                os.unlink(link)
            os.symlink(source, link)
    if not check:
        for name in stale:
            os.unlink(os.path.join(folder, name))
    what = "the project's skills"
    rows = []
    if made or stale:
        parts = []
        if made:
            parts.append("%s %d in %s" % ("would link" if check else "linked", len(made), folder))
        if stale:
            parts.append("%s %d removed from project" % ("would remove" if check else "removed", len(stale)))
        rows.append(_row(what, "would" if check else "changed", "%s; %d were in place" % (", ".join(parts), linked)))
    elif linked:
        rows.append(_row(what, "ok", "%d linked in %s" % (linked, folder)))
    if taken:
        rows.append(_row("project skills by the same name", "warn",
                         "%s already holds %s: project copy not linked" % (folder, ", ".join(taken))))
    return rows


def sync_project_hooks(slug, checkout, shell_hooks, check=False):
    """Claude Code loads `.claude/settings.json` natively per checkout; global
    settings are not mutated with project-specific hooks."""
    return []


def prepare_channel(name, check=False):
    """Make this tool's bridge for a chat channel ready: its plugin installed,
    and switched OFF for every session. The manager's session alone switches
    it on when it starts (see start), so one session reads the channel and
    never two."""
    if name not in CHANNEL_PLUGINS:
        raise RuntimeError("Claude Code has no bridge for the %s channel" % name)
    plugin = CHANNEL_PLUGINS[name]
    rows = []
    installed = plugin in (_run(["plugin", "list"]).stdout or "")
    if installed:
        rows.append(_row("the chat bridge", "ok", "the %s plugin is installed" % plugin))
    elif check:
        rows.append(_row("the chat bridge", "would", "the %s plugin is not installed (would install it)" % plugin))
    else:
        p = _run(["plugin", "install", plugin])
        source = MARKETPLACES.get(plugin.split("@", 1)[-1])
        if p.returncode != 0 and source:
            _run(["plugin", "marketplace", "add", source])
            p = _run(["plugin", "install", plugin])
        if p.returncode != 0:
            return rows + [_row("the chat bridge", "failed", "the %s plugin could not be installed: %s"
                                % (plugin, _last_line(p)))]
        installed = True
        rows.append(_row("the chat bridge", "changed", "installed the %s plugin" % plugin))

    def off():
        _path, settings = _settings()
        return isinstance(settings, dict) and isinstance(settings.get("enabledPlugins"), dict) \
            and settings["enabledPlugins"].get(plugin) is False
    what = "the bridge in other sessions"
    if off():
        rows.append(_row(what, "ok", "the plugin is off for every session but the manager's"))
    elif check or not installed:
        rows.append(_row(what, "would", "the plugin is not switched off for other sessions (would switch it off; the "
                                        "manager turns it on for itself)"))
    else:
        p = _run(["plugin", "disable", plugin])
        if off():
            rows.append(_row(what, "changed", "switched the plugin off for every session but the manager's"))
        else:
            rows.append(_row(what, "failed", "the plugin could not be switched off for other sessions (%s): every "
                                             "session would read the channel" % _last_line(p)))
    return rows


def link_machines(check=False):
    """Let a session on another of the user's machines message a session
    here: Remote Control on for every session, in the user's own settings."""
    what = "messages between machines"
    path, settings = _settings()
    if settings is None:
        return [_row(what, "failed", "%s is not valid JSON; left alone. Mend it, or turn Remote Control on for all "
                                     "sessions in the tool's own /config" % path)]
    if settings.get("remoteControlAtStartup") is True:
        return [_row(what, "ok", "Remote Control is on for every session")]
    if check:
        return [_row(what, "would", "Remote Control is off (would turn it on for every session)")]
    settings["remoteControlAtStartup"] = True
    _save_settings(path, settings)
    return [_row(what, "changed", "turned Remote Control on for every session, so the other machine's sessions can "
                                  "message this one's")]


# --- what a session is asking ---------------------------------------------------

def _transcripts():
    return os.environ.get("ZUUBA_TRANSCRIPTS") or os.path.expanduser("~/.claude/projects")


def _transcript(session_id):
    hits = glob.glob(os.path.join(_transcripts(), "*", session_id + ".jsonl")) if session_id else []
    return hits[0] if hits else None


def _tail(path, tail_bytes=400_000):
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - tail_bytes))
            lines = fh.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return [r for r in rows if isinstance(r, dict)]


def asking(session_id):
    """The open question at the end of a session: a question dialog nobody
    answered, else a tool call waiting for permission, else the last thing it
    said. None when its transcript cannot be found."""
    path = _transcript(session_id)
    if not path:
        return None
    asked, answered, text, tools = None, set(), None, []
    for row in _tail(path):
        content = (row.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if row.get("type") == "assistant" and block.get("type") == "tool_use":
                tools.append(block)
                if block.get("name") == "AskUserQuestion":
                    asked = {"id": block.get("id"), "questions": (block.get("input") or {}).get("questions")}
            elif block.get("type") == "tool_result":
                answered.add(block.get("tool_use_id"))
            elif row.get("type") == "assistant" and block.get("type") == "text" and block.get("text", "").strip():
                text = block["text"].strip()
    if asked and asked["id"] not in answered:
        return {"kind": "question_dialog", "questions": asked["questions"], "call_id": asked["id"]}
    # Any other tool call left without a result (in a parallel batch it need
    # not be the last one): the session waits on a permission prompt, which
    # only the user can answer.
    open_calls = [b for b in tools if b.get("id") not in answered]
    if open_calls:
        inp = open_calls[-1].get("input") or {}
        return {"kind": "permission_prompt", "tool": open_calls[-1].get("name"),
                "detail": str(inp.get("command") or inp.get("file_path") or "")[:300], "call_id": open_calls[-1].get("id")}
    if text:
        return {"kind": "last_message", "text": text[-2000:]}
    return None


def manager_quota(session_id):
    """Look for a provider error on the latest turn, never words in a normal answer."""
    return bool(session_quota(session_id))


def session_quota(session_id):
    """Whether this session's latest turn ended on the provider's usage limit,
    read from the error the tool recorded, never from words in an answer.
    None when the session's record cannot be found."""
    path = _transcript(session_id)
    if not path:
        return None
    for row in reversed(_tail(path) if path else []):
        if row.get("type") == "system" and row.get("subtype") == "api_error":
            err = row.get("error") or {}
            if isinstance(err, dict) and (err.get("status") == 429 or err.get("statusCode") == 429):
                return True
        if row.get("type") == "assistant":
            if not (row.get("isApiErrorMessage") or row.get("error")):
                return False
            content = (row.get("message") or {}).get("content") or []
            text = " ".join(b.get("text", "") for b in content if isinstance(b, dict))
            return row.get("error") == "rate_limit" or is_quota_error(text)
    return False


def manager_quota_until(session_id):
    """ISO UTC timestamp when the provider says the latest turn's quota resets, or None."""
    path = _transcript(session_id)
    for row in reversed(_tail(path) if path else []):
        if row.get("type") != "assistant":
            continue
        if not (row.get("isApiErrorMessage") or row.get("error")):
            return None
        params = row.get("apiErrorParams")
        rl_info = params.get("rate_limit_info") if isinstance(params, dict) else None
        for source in (row.get("quotaLimits"), rl_info):
            if not isinstance(source, dict):
                continue
            resets = source.get("resetsAt")
            if isinstance(resets, (int, float)) and not isinstance(resets, bool) and resets > 0:
                sec = resets / 1000.0 if resets > 10_000_000_000 else float(resets)
                try:
                    return dt.datetime.fromtimestamp(sec, dt.timezone.utc).isoformat()
                except (OverflowError, OSError, ValueError):
                    return None
        return None
    return None


def final_message(session_id):
    """(key, text) of the last thing a session said; the key is the same for
    the same message every time it is read. (None, None) when there is none."""
    path = _transcript(session_id)
    if not path:
        return None, None
    key, text = None, None
    for row in _tail(path):
        if row.get("type") != "assistant":
            continue
        content = (row.get("message") or {}).get("content")
        texts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"] \
            if isinstance(content, list) else []
        said = "\n".join(t for t in texts if t.strip()).strip()
        if said:
            key, text = row.get("uuid") or (row.get("message") or {}).get("id"), said
    if not text:
        return None, None
    return key or hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16], text


# --- spend ----------------------------------------------------------------------

# Spend is measured in INPUT-EQUIVALENT TOKENS: each kind of token weighted by
# its price relative to a fresh input token on the same model. The absolute
# price differs by model, which is why a budget is kept in this unit rather
# than in money (a money figure would need a rate table that goes stale).
# Output and both cache writes hold across current Claude models; a cache read
# does not, so it is looked up by the model's id (first matching prefix in
# CACHE_READ_BY_MODEL) and falls back to WEIGHTS["cache_read"]. Read from
# Anthropic's pricing page on 2026-12-07.
WEIGHTS = {"input": 1.0, "cache_write_5m": 1.25, "cache_write_1h": 2.0, "cache_read": 0.1, "output": 5.0}
CACHE_READ_BY_MODEL = (("claude-fable-5-2", 0.025), ("claude-mythos-5-2", 0.025),
                       ("claude-opus-5-5", 0.05), ("claude-sonnet-5-5", 0.05))
EMPTY = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "calls": 0, "iet": 0.0}


def _cache_read_weight(model):
    model = str(model or "")
    for prefix, weight in CACHE_READ_BY_MODEL:
        if model.startswith(prefix):
            return weight
    return WEIGHTS["cache_read"]


def _iet(usage, model=None):
    cw = int(usage.get("cache_creation_input_tokens") or 0)
    split = usage.get("cache_creation") or {}
    cw_1h = int(split.get("ephemeral_1h_input_tokens") or 0) if isinstance(split, dict) else 0
    cw_1h = min(cw_1h, cw)
    return (int(usage.get("input_tokens") or 0) * WEIGHTS["input"]
            + (cw - cw_1h) * WEIGHTS["cache_write_5m"]
            + cw_1h * WEIGHTS["cache_write_1h"]
            + int(usage.get("cache_read_input_tokens") or 0) * _cache_read_weight(model)
            + int(usage.get("output_tokens") or 0) * WEIGHTS["output"])


def spend(since):
    """({session id: totals}, {model: totals}) for every response after
    `since` (an aware datetime), from every transcript on this machine. Each
    totals has the keys of EMPTY; "iet" is input-equivalent tokens.

    A helper's transcript carries the session id of the session that started
    it, so a worker's helpers count against the worker."""
    seen, per_sid, per_model = set(), {}, {}
    cutoff = since.timestamp()
    for path in glob.glob(os.path.join(_transcripts(), "**", "*.jsonl"), recursive=True):
        try:
            if os.path.getmtime(path) < cutoff:
                continue
            fh = open(path, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"usage"' not in line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                msg = row.get("message") or {}
                usage = msg.get("usage")
                if not isinstance(usage, dict):
                    continue
                try:
                    when = dt.datetime.fromisoformat(str(row.get("timestamp")).replace("Z", "+00:00"))
                except ValueError:
                    continue
                if when.tzinfo is None or when < since:
                    continue
                # One response is written once per content block; count it once.
                key = (msg.get("id"), row.get("requestId"))
                if key != (None, None):
                    if key in seen:
                        continue
                    seen.add(key)
                tokens = {
                    "input": int(usage.get("input_tokens") or 0),
                    "cache_write": int(usage.get("cache_creation_input_tokens") or 0),
                    "cache_read": int(usage.get("cache_read_input_tokens") or 0),
                    "output": int(usage.get("output_tokens") or 0),
                }
                iet = _iet(usage, msg.get("model"))
                for bucket, k in ((per_sid, row.get("sessionId") or "?"), (per_model, msg.get("model") or "?")):
                    acc = bucket.setdefault(k, dict(EMPTY))
                    for t, v in tokens.items():
                        acc[t] += v
                    acc["calls"] += 1
                    acc["iet"] += iet
    return per_sid, per_model
