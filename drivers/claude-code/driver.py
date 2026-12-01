"""claude-code: the AI tool driver for Claude Code.

Everything Zuuba knows about Claude Code is in this file: how its
command-line tool starts, lists, resumes and stops background sessions, where
it keeps transcripts and what a row in one looks like, what its tokens cost
relative to each other, and how its chat plugins are switched on. The engine
calls the functions listed in drivers/README.md and nothing else.

Settings (environment):
  ZUUBA_CLAUDE        the claude binary (default: Claude Code's app bundle when
                      it holds the same binary as claude on PATH, else claude
                      on PATH)
  ZUUBA_TRANSCRIPTS   where transcripts are (default ~/.claude/projects)
  TELEGRAM_STATE_DIR  the Telegram plugin's own setting for its state folder
"""

import datetime as dt
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess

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

# The model for each kind of job that setup proposes for this tool: the ones
# Zuuba was built with. A project's profile holds its own answers.
DEFAULT_JOBS = {
    "manager": {"model": "opus", "effort": "medium"},
    "plan": {"model": "opus", "effort": "xhigh"},
    "build": {"model": "opus", "effort": "high"},
    "review": {"model": "opus", "effort": "xhigh"},
    "procedure": {"model": "sonnet", "effort": "high"},
    "log_reading": {"model": "haiku", "effort": "low"},
    "relay": {"model": "sonnet"},
    "research": {"model": "opus", "effort": "high"},
}

# How this tool starts each of Zuuba's own playbooks.
PLAYBOOK_PROMPTS = {"manager": "/zuuba run", "relay": "/zuuba relay"}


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


def resume(session_id, name, message, cwd):
    """Continue a session whose process has stopped, with `message` as its
    next prompt. A live session has an inbox of its own and is not resumed."""
    p = _run(["--bg", "--resume", session_id, "--name", name, "--permission-mode", "auto", "--", message], cwd)
    return {"ok": p.returncode == 0,
            "error": None if p.returncode == 0 else "claude --bg --resume failed: " + (p.stderr or p.stdout).strip()[:400]}


def stop(target):
    """Stop a session by name, short id or session id. True when the tool
    said it stopped; the caller checks the list to be sure."""
    return _run(["stop", target]).returncode == 0


def playbook_prompt(role):
    return PLAYBOOK_PROMPTS[role]


def watch_hint(name):
    """What a person types to see a session."""
    return "claude attach %s" % name


def channel(name):
    """Where this tool's bridge for a chat channel keeps its state."""
    if name not in CHANNEL_PLUGINS:
        raise RuntimeError("Claude Code has no bridge for the %s channel" % name)
    return {"plugin": CHANNEL_PLUGINS[name],
            "state_dir": os.environ.get("TELEGRAM_STATE_DIR") or os.path.expanduser("~/.claude/channels/" + name)}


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
        return {"kind": "question_dialog", "questions": asked["questions"]}
    # Any other tool call left without a result (in a parallel batch it need
    # not be the last one): the session waits on a permission prompt, which
    # only the user can answer.
    open_calls = [b for b in tools if b.get("id") not in answered]
    if open_calls:
        inp = open_calls[-1].get("input") or {}
        return {"kind": "permission_prompt", "tool": open_calls[-1].get("name"),
                "detail": str(inp.get("command") or inp.get("file_path") or "")[:300]}
    if text:
        return {"kind": "last_message", "text": text[-2000:]}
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
# its price relative to a fresh input token on the same model. These ratios
# hold across current Claude models; the absolute price differs by model, which
# is why a budget is kept in this unit rather than in money (a money figure
# would need a rate table that goes stale).
WEIGHTS = {"input": 1.0, "cache_write_5m": 1.25, "cache_write_1h": 2.0, "cache_read": 0.1, "output": 5.0}
EMPTY = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "calls": 0, "iet": 0.0}


def _iet(usage):
    cw = int(usage.get("cache_creation_input_tokens") or 0)
    split = usage.get("cache_creation") or {}
    cw_1h = int(split.get("ephemeral_1h_input_tokens") or 0) if isinstance(split, dict) else 0
    cw_1h = min(cw_1h, cw)
    return (int(usage.get("input_tokens") or 0) * WEIGHTS["input"]
            + (cw - cw_1h) * WEIGHTS["cache_write_5m"]
            + cw_1h * WEIGHTS["cache_write_1h"]
            + int(usage.get("cache_read_input_tokens") or 0) * WEIGHTS["cache_read"]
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
                iet = _iet(usage)
                for bucket, k in ((per_sid, row.get("sessionId") or "?"), (per_model, msg.get("model") or "?")):
                    acc = bucket.setdefault(k, dict(EMPTY))
                    for t, v in tokens.items():
                        acc[t] += v
                    acc["calls"] += 1
                    acc["iet"] += iet
    return per_sid, per_model
