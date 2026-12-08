"""antigravity: the AI tool driver for Google Antigravity (agy CLI & desktop).

Everything Zuuba knows about Antigravity is in this file: how skills and guard
hooks are installed as one live, zero-copy plugin under
`$ANTIGRAVITY_CONFIG_DIR/plugins/zuuba/`, how background sessions run through
the `agy` CLI (or the local `ConversationService` when present), and how
transcripts and token usage are read from `transcript.jsonl` and `stream-json`
logs. The engine calls the functions listed in drivers/README.md and nothing
else.

Settings (environment):
  ZUUBA_AGY                 the agy binary (default: `agy` on PATH)
  ANTIGRAVITY_CONFIG_DIR    Antigravity's global config dir (default ~/.gemini/config)
  ZUUBA_ANTIGRAVITY_DATA    where brain transcripts live (default ~/.gemini/antigravity
                            and ~/.gemini/antigravity-cli)
  ANTIGRAVITY_LS_ADDRESS    optional local ConversationService host:port
  ANTIGRAVITY_CSRF_TOKEN    CSRF token paired with ANTIGRAVITY_LS_ADDRESS
  ANTIGRAVITY_PROJECT_ID    optional project id for ConversationService
"""

import datetime as dt
import glob
import hashlib
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote, urlsplit

NAME = "antigravity"

DESKTOP_APP = "/Applications/Antigravity.app"

INSTRUCTION_FILES = ("GEMINI.md", "AGENTS.md")

# Tier aliases accepted across Antigravity CLI, ConversationService, and subagents.
MODELS = ("pro", "flash", "flash_lite")
EFFORTS = ("low", "medium", "high")

# Token-optimized defaults following decision 0040:
# - One model builds (`pro`); hard work raises effort (`high`).
# - Fast tier (`flash`) runs deterministic procedures and relay.
# - Lightest tier (`flash_lite`) runs log reading at medium effort.
DEFAULT_JOBS = {
    "manager": {"model": "pro", "effort": "medium"},
    "plan": {"model": "pro", "effort": "high"},
    "build": {"model": "pro", "effort": "medium"},
    "build_hard": {"model": "pro", "effort": "high"},
    "review": {"model": "pro", "effort": "high"},
    "procedure": {"model": "flash", "effort": "medium"},
    "log_reading": {"model": "flash_lite", "effort": "medium"},
    "relay": {"model": "flash"},
    "research": {"model": "pro", "effort": "medium"},
}

PLAYBOOK_PROMPTS = {"manager": "/zuuba run", "relay": "/zuuba relay"}

# Official documentation sources checked when refreshing models, flags and guides.
SOURCES = {
    "sitemap": "https://antigravity.google/llms.txt",
    "cli": "https://antigravity.google/docs/cli/reference.md",
    "plugins": "https://antigravity.google/docs/plugins.md",
    "hooks": "https://antigravity.google/docs/hooks.md",
    "changelog": "https://antigravity.google/docs/changelog.md",
}

HERE = os.path.dirname(os.path.realpath(__file__))
ZUUBA_ROOT = os.path.dirname(os.path.dirname(HERE))

PLUGIN_MANIFEST = {
    "name": "zuuba",
    "displayName": "Zuuba",
    "version": "1.0.0",
    "description": "Zuuba engineering manager playbooks and guard hooks.",
}

# Gemini token weights relative to a fresh input token.
WEIGHTS = {"input": 1.0, "cache_write": 1.0, "cache_read": 0.1, "output": 6.0}
EMPTY = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "calls": 0, "iet": 0.0}


def _config_dir():
    return os.environ.get("ANTIGRAVITY_CONFIG_DIR") or os.path.expanduser("~/.gemini/config")


def _plugin_dir():
    return os.path.join(_config_dir(), "plugins", "zuuba")


def _data_dirs():
    override = os.environ.get("ZUUBA_ANTIGRAVITY_DATA")
    if override:
        return [p for p in override.split(os.pathsep) if p]
    return [os.path.expanduser("~/.gemini/antigravity"), os.path.expanduser("~/.gemini/antigravity-cli")]


def _state_dir():
    return os.path.join(_config_dir(), "zuuba-sessions")


def _registry_path():
    return os.path.join(_state_dir(), "registry.json")


def binary():
    override = os.environ.get("ZUUBA_AGY")
    if override:
        return override
    return shutil.which("agy") or "agy"


def _has_cli():
    b = binary()
    return os.path.isfile(b) and os.access(b, os.X_OK)


def _has_ls():
    return bool(os.environ.get("ANTIGRAVITY_LS_ADDRESS") and os.environ.get("ANTIGRAVITY_CSRF_TOKEN"))


def _has_desktop():
    # Only check /Applications when this HOME already has Antigravity config,
    # keeping sealed temporary-HOME tests isolated from the host machine.
    return os.path.isdir(_config_dir()) and os.path.isdir(DESKTOP_APP)


def _run(args, cwd=None):
    return subprocess.run([binary()] + args, cwd=cwd, capture_output=True, text=True)


def _row(what, state, found):
    return {"what": what, "state": state, "found": found}


def _last_line(p):
    lines = [line.strip() for line in ((p.stdout or "") + "\n" + (p.stderr or "")).splitlines() if line.strip()]
    return lines[-1][:200] if lines else "it said nothing"


def _load_registry():
    path = _registry_path()
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.zuuba-%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False, sort_keys=True)
        fh.write("\n")
    if os.path.exists(path):
        shutil.copymode(path, tmp)
    os.replace(tmp, path)


def _save_registry(data):
    _save_json(_registry_path(), data)


def _pid_alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _ls_call(method, body):
    addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS")
    token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN")
    if not addr or not token:
        raise RuntimeError("Antigravity ConversationService environment variables are not set")
    url = "http://%s/product.v1.ConversationService/%s" % (addr, method)
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": token,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise RuntimeError("ConversationService/%s failed: %s" % (method, e))


def _read_jsonl(path, tail_bytes=400_000):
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
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _session_id_from_log(log_path):
    if not log_path or not os.path.isfile(log_path):
        return None
    for row in _read_jsonl(log_path, tail_bytes=64_000):
        for key in ("conversation_id", "conversationId", "session_id", "sessionId"):
            if row.get(key):
                return str(row[key])
    return None


def _transcript_path(session_id):
    if not session_id:
        return None
    for base in _data_dirs():
        candidate = os.path.join(base, "brain", session_id, ".system_generated", "logs", "transcript.jsonl")
        if os.path.isfile(candidate):
            return candidate
    return None


def _log_for_session(session_id):
    for entry in _load_registry().values():
        if isinstance(entry, dict) and entry.get("session_id") == session_id:
            log = entry.get("log")
            if log and os.path.isfile(log):
                return log
    return None


# --- sessions -------------------------------------------------------------------

def _live_store(index):
    """Confirm the provider still owns the index or a conversation's presence.
    Both the summary's running state and unlocked presence files survive exit."""
    presence = index.parent / "presence"
    cmd = ["lsof", "-nP", "+c", "0", "-Fpcn"]
    if presence.is_dir():
        cmd.extend(["+d", str(presence)])
    cmd.append(str(index))
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError("could not check Antigravity's open conversations") from error
    # lsof exits 1 without diagnostics for an empty selection.
    if result.returncode not in (0, 1) or (result.returncode and result.stderr.strip()):
        raise RuntimeError("could not check Antigravity's open conversations")
    online = provider = False
    opened = set()
    for line in result.stdout.splitlines():
        if line.startswith("c"):
            provider = line[1:] in ("language_server", "agy", "Antigravity")
        elif provider and line.startswith("n"):
            path = Path(line[1:])
            if path == index:
                online = True
            elif path.parent == presence and path.suffix == ".lock":
                opened.add(path.stem)
    return online, opened


def external_sessions(trees):
    """Top-level App and CLI chats open or in Running, including background work."""
    roots = [os.path.realpath(t) for t in trees]
    rows = []
    for folder in _data_dirs():
        index = Path(folder).resolve() / "conversation_summaries.db"
        if not index.is_file():
            continue
        online, opened = _live_store(index)
        if not online and not opened:
            continue
        # The App groups background work (including subagents) under its parent
        # in Running even after the user switches away from that conversation.
        placeholders = ",".join("?" for _ in opened) or "NULL"
        query = ("SELECT conversation_id, title, workspace_uris, status, not_fully_idle FROM conversation_summaries "
                 "WHERE NOT killed AND parent_conversation_id = '' AND ((? AND (not_fully_idle OR "
                 "status = 'CASCADE_RUN_STATUS_RUNNING')) OR conversation_id IN (" + placeholders + "))")
        try:
            with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                for sid, title, uris, status, background in db.execute(query, (online, *opened)):
                    for uri in json.loads(uris):
                        url = urlsplit(uri)
                        if url.scheme != "file" or url.netloc not in ("", "localhost") or not url.path.startswith("/"):
                            continue
                        path = os.path.realpath(unquote(url.path))
                        if any(os.path.commonpath((path, root)) == root for root in roots):
                            working = background or status == "CASCADE_RUN_STATUS_RUNNING"
                            rows.append({"name": title or sid[:8], "session_id": sid,
                                         "state": "working" if working else "idle", "cwd": path, "kind": "interactive",
                                         "desktop_store": str(index.parent)})
                            break
        except (sqlite3.Error, TypeError, ValueError) as error:
            raise RuntimeError("could not read Antigravity's project session metadata") from error
    return rows


def _desktop_log(session_id, store):
    """The same App or CLI store that supplied the project-scoped inventory row."""
    if not isinstance(session_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", session_id) or not store:
        return None
    if store not in {os.path.realpath(folder) for folder in _data_dirs()}:
        return None
    path = Path(store) / "brain" / session_id / ".system_generated" / "logs" / "transcript.jsonl"
    return path if path.resolve() == path else None


def desktop_progress(session):
    path = _desktop_log(session.get("session_id"), session.get("desktop_store"))
    if path:
        for row in reversed(_read_jsonl(path)):
            if row.get("type") == "USER_INPUT":
                break
            if row.get("type") == "PLANNER_RESPONSE":
                for call in row.get("tool_calls") or []:
                    if isinstance(call, dict) and call.get("name") == "ask_question":
                        args = call.get("args")
                        for q in (args.get("questions") or []) if isinstance(args, dict) else []:
                            text = q.get("question") if isinstance(q, dict) else None
                            if isinstance(text, str) and text.strip():
                                return {"summary": ("Asked: " + text.strip())[:600], "updated_at": row.get("created_at")}
                content = row.get("content")
                if isinstance(content, str) and content.strip():
                    return {"summary": content.strip()[:600], "updated_at": row.get("created_at")}
    return {"summary": None}


# The provider hook is the sole consumer. Its heartbeat binds a queued request to
# one live App/CLI store, conversation, workspace set and current execution.
_MAIL_TTL = 300


def _mailbox(create=False):
    folder = Path(_config_dir()) / "zuuba-desktop-control"
    if create:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not folder.exists():
        return None
    st = folder.lstat()
    if folder.is_symlink() or not folder.is_dir() or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise RuntimeError("The desktop control mailbox is not private to the current user")
    path = folder / "mail.sqlite"
    if path.is_symlink():
        raise RuntimeError("Invalid desktop control mailbox")
    if not path.exists() and not create:
        return None
    db = sqlite3.connect(path.as_uri() + ("?mode=rwc" if create else "?mode=rw"), uri=True, timeout=1)
    if create:
        db.execute("CREATE TABLE IF NOT EXISTS turns (id TEXT PRIMARY KEY, workspaces TEXT, prompt_hash TEXT, "
                   "invocation INTEGER, seen REAL, action TEXT, message TEXT, expires REAL)")
    return db


def _mail_id(path):
    return hashlib.sha256(os.fsencode(path)).hexdigest()


def desktop_hook(event):
    """Deliver a one-shot user instruction at a provider-owned PreInvocation boundary."""
    kind = event.get("hookEventName")
    if kind not in ("PreInvocation", "Stop"):
        return {}
    sid = event.get("conversationId")
    hint = event.get("transcriptPath")
    if not isinstance(hint, str):
        return {}
    # Compare only against the canonical, provider-defined transcript location.
    target = Path(hint).expanduser()
    if len(target.parents) < 5:
        return {}
    log = _desktop_log(sid, str(target.parents[4]))
    if not log or target != log:
        return {}
    key = _mail_id(log)
    now = time.time()
    with closing(_mailbox(create=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM turns WHERE seen < ?", (now - _MAIL_TTL,))
        if kind == "Stop":
            db.execute("DELETE FROM turns WHERE id = ?", (key,))
            return {}
        paths = event.get("workspacePaths")
        invocation = event.get("invocationNum")
        if (not isinstance(invocation, int) or invocation < 0 or not isinstance(paths, list)
                or not paths or not all(isinstance(p, str) and os.path.isabs(p) for p in paths)):
            db.execute("DELETE FROM turns WHERE id = ?", (key,))
            return {}
        roots = json.dumps(sorted({_mail_id(os.path.realpath(p)) for p in paths}))
        prompt = event.get("lastUserInput") or ""
        if not isinstance(prompt, str):
            return {}
        digest = hashlib.sha256(prompt.encode()).hexdigest()
        old = db.execute("SELECT workspaces,prompt_hash,invocation,action,message,expires FROM turns WHERE id=?",
                         (key,)).fetchone()
        if old and invocation > 0 and (roots, digest, invocation) == old[:3]:
            # A duplicate hook callback leaves a newly queued instruction for the next invocation.
            return {}
        db.execute("INSERT OR REPLACE INTO turns (id, workspaces, prompt_hash, invocation, seen) VALUES(?,?,?,?,?)",
                   (key, roots, digest, invocation, now))
        if old and old[0] == roots and old[1] == digest and invocation > old[2] and old[5] and now < old[5]:
            if old[3] == "send":
                return {"injectSteps": [{"userMessage": old[4]}]}
            if old[3] == "stop":
                return {"terminationBehavior": "terminate", "injectSteps": [
                    {"errorMessage": {"userMessage": "Zuuba received your request to stop this turn."}}]}
    return {}


def _desktop_request(session, action=None, message=None):
    path = _desktop_log(session.get("session_id"), session.get("desktop_store"))
    if not path or session.get("state") != "working" or not session.get("cwd"):
        return {"ok": False, "detail": "Antigravity has no active desktop turn for this session."}
    now = time.time()
    key = _mail_id(path)
    try:
        mailbox = _mailbox()
        if mailbox is not None:
            with closing(mailbox) as db, db:
                if action:
                    db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT workspaces, seen, expires FROM turns WHERE id=?", (key,)).fetchone()
                if row and now - _MAIL_TTL <= row[1] <= now and _mail_id(os.path.realpath(session["cwd"])) in json.loads(row[0]):
                    if action is None:
                        return {"ok": True}
                    if row[2] and row[2] > now:
                        return {"ok": False, "detail": "An earlier instruction is still queued for this session."}
                    db.execute("UPDATE turns SET action=?,message=?,expires=? WHERE id=?",
                               (action, message, now + _MAIL_TTL, key))
                    return {"ok": True, "detail": "Queued for this turn’s next model invocation; expires in 5 minutes."}
    except (OSError, sqlite3.Error, RuntimeError, ValueError):
        return {"ok": False, "detail": "The Antigravity desktop control mailbox is unavailable."}
    return {"ok": False, "detail": "This Antigravity turn has no recent control hook check-in."}


def desktop_actions(session):
    return ["send", "stop"] if _desktop_request(session)["ok"] else []


def desktop_control(session, action, message):
    if action not in ("send", "stop") or (action == "send" and
            (not isinstance(message, str) or not message.strip() or len(message) > 4000)):
        return {"ok": False, "detail": "Expected send with a message of 1–4000 characters, or stop."}
    return _desktop_request(session, action, message if action == "send" else None)


def sessions():
    """Every Antigravity session Zuuba started on this machine."""
    reg = _load_registry()
    changed = False
    found = []
    for name, entry in sorted(reg.items()):
        if not isinstance(entry, dict):
            continue
        sid = entry.get("session_id")
        if entry.get("provisional_id") and entry.get("log"):
            real_id = _session_id_from_log(entry["log"])
            if real_id and real_id != sid:
                sid = real_id
                entry["session_id"] = real_id
                entry["short_id"] = real_id[:8]
                entry["provisional_id"] = False
                changed = True
        pid = entry.get("pid")
        mode = entry.get("mode") or "cli"
        if entry.get("stopped"):
            state = "ended"
        elif mode == "ls" and _has_ls() and sid:
            try:
                conv = _ls_call("GetConversation", {"conversationId": sid}).get("conversation") or {}
                rs = (conv.get("state") or {}).get("runState")
                if rs == "RUN_STATE_RUNNING":
                    state = "working"
                elif rs == "RUN_STATE_CANCELLING":
                    state = "ended"
                else:
                    state = "idle"
            except RuntimeError:
                state = "idle"
        else:
            state = "working" if _pid_alive(pid) else "idle"
        found.append({
            "name": str(entry.get("name") or name),
            "session_id": sid,
            "short_id": entry.get("short_id") or (sid[:8] if sid else None),
            "state": state,
            "waiting_for": None,
            "cwd": entry.get("cwd"),
            "started_at": entry.get("started_at"),
            "pid": pid if (mode == "cli" and _pid_alive(pid)) else None,
            "kind": entry.get("kind") or "bg",
        })
    if changed:
        _save_registry(reg)
    return found


def start(name, prompt, cwd, model, effort=None, channel=None, advisor=None):
    """Start a background Antigravity session via `agy` CLI or ConversationService."""
    if channel:
        return {"ok": False, "error": "Antigravity has no built-in bridge for the %s channel" % channel,
                "output": "", "short_id": None}
    os.makedirs(_state_dir(), exist_ok=True)
    if _has_cli():
        provisional = uuid.uuid4().hex
        short = provisional[:8]
        safe = re.sub(r"[^a-zA-Z0-9._-]", "_", name)
        log_path = os.path.join(_state_dir(), "%s-%s.jsonl" % (safe, short))
        cmd = [binary(), "-p", prompt, "--output-format", "stream-json", "--model", model]
        if cwd:
            cmd += ["--add-dir", os.path.realpath(cwd)]
        try:
            log_fh = open(log_path, "wb")
        except OSError as e:
            return {"ok": False, "unstarted": True, "error": "could not open session log: %s" % e, "output": "", "short_id": None}
        try:
            proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=log_fh, stderr=subprocess.STDOUT,
                                    start_new_session=True)
        except OSError as e:
            log_fh.close()
            return {"ok": False, "unstarted": True, "error": "agy failed: %s" % e, "output": "", "short_id": None}
        log_fh.close()

        real_id = None
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            real_id = _session_id_from_log(log_path)
            if real_id:
                break
            if proc.poll() is not None:
                break
            time.sleep(0.05)

        if proc.poll() not in (None, 0) and not real_id:
            try:
                err_text = open(log_path, encoding="utf-8", errors="replace").read().strip()[:400]
            except OSError:
                err_text = "exit %d" % proc.returncode
            return {"ok": False, "unstarted": is_quota_error(err_text), "error": "agy failed: " + err_text, "output": err_text[:300], "short_id": None}

        sid = real_id or provisional
        short = sid[:8]
        reg = _load_registry()
        reg[name] = {
            "name": name,
            "session_id": sid,
            "short_id": short,
            "provisional_id": real_id is None,
            "pid": proc.pid,
            "cwd": cwd,
            "model": model,
            "effort": effort,
            "log": log_path,
            "mode": "cli",
            "kind": "bg",
            "stopped": False,
            "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
        _save_registry(reg)
        return {"ok": True, "error": None, "output": "started pid %d" % proc.pid, "short_id": short}

    if _has_ls():
        body = {
            "title": name,
            "model": model,
            "tags": ["zuuba"],
            "prompt": [{"text": prompt}],
        }
        if os.environ.get("ANTIGRAVITY_PROJECT_ID"):
            body["projectId"] = os.environ["ANTIGRAVITY_PROJECT_ID"]
        try:
            resp = _ls_call("CreateConversation", body)
        except RuntimeError as e:
            return {"ok": False, "error": str(e), "output": "", "short_id": None}
        conv = resp.get("conversation") or {}
        sid = conv.get("id")
        if not sid:
            return {"ok": False, "error": "ConversationService returned no conversation id", "output": "", "short_id": None}
        short = sid[:8]
        reg = _load_registry()
        reg[name] = {
            "name": name,
            "session_id": sid,
            "short_id": short,
            "provisional_id": False,
            "pid": None,
            "cwd": cwd,
            "model": model,
            "effort": effort,
            "log": None,
            "mode": "ls",
            "kind": "bg",
            "stopped": False,
            "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
        _save_registry(reg)
        return {"ok": True, "error": None, "output": "created conversation %s" % short, "short_id": short}

    return {"ok": False, "error": "Antigravity CLI (`agy`) is not on PATH and no local language server is active",
            "output": "", "short_id": None}


def resume(session_id, name, message, cwd, model=None, effort=None, advisor=None):
    """Continue a stopped Antigravity CLI session."""
    if not _has_cli():
        return {"ok": False, "error": "Antigravity CLI (`agy`) is required to resume a stopped background session"}
    os.makedirs(_state_dir(), exist_ok=True)
    safe = re.sub(r"[^a-zA-Z0-9._-]", "_", name)
    log_path = os.path.join(_state_dir(), "%s-%s-resume-%d.jsonl" % (safe, session_id[:8], int(time.time())))
    cmd = [binary(), "--resume", session_id, "-p", message, "--output-format", "stream-json"]
    if model:
        cmd += ["--model", model]
    if cwd:
        cmd += ["--add-dir", os.path.realpath(cwd)]
    try:
        log_fh = open(log_path, "wb")
    except OSError as e:
        return {"ok": False, "unstarted": True, "error": "could not open resume log: %s" % e}
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=log_fh, stderr=subprocess.STDOUT,
                                start_new_session=True)
    except OSError as e:
        log_fh.close()
        return {"ok": False, "unstarted": True, "error": "agy --resume failed: %s" % e}
    log_fh.close()

    time.sleep(0.1)
    if proc.poll() not in (None, 0):
        try:
            err_text = open(log_path, encoding="utf-8", errors="replace").read().strip()[:400]
        except OSError:
            err_text = "exit %d" % proc.returncode
        return {"ok": False, "error": "agy --resume failed: " + err_text}

    reg = _load_registry()
    entry = reg.get(name) or {"name": name, "session_id": session_id, "short_id": session_id[:8], "cwd": cwd, "kind": "bg"}
    entry.update(pid=proc.pid, log=log_path, mode="cli", stopped=False, provisional_id=False)
    if model:
        entry["model"] = model
    if effort:
        entry["effort"] = effort
    reg[name] = entry
    _save_registry(reg)
    return {"ok": True, "error": None}


def stop(target):
    """Stop a tracked Antigravity session by name, short id or session id."""
    reg = _load_registry()
    matched = None
    for name, entry in reg.items():
        if not isinstance(entry, dict):
            continue
        if target in (name, entry.get("session_id"), entry.get("short_id")):
            matched = name
            break
    if matched is None:
        return False
    entry = reg[matched]
    pid = entry.get("pid")
    if _pid_alive(pid):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    entry["stopped"] = True
    _save_registry(reg)
    return True


def playbook_prompt(role):
    return PLAYBOOK_PROMPTS[role]


def watch_hint(name):
    return "agy --resume %s" % name


QUOTA_RE = re.compile(
    r"rate[\s_-]*limit|resource_exhausted|quota[\s_-]*exceeded|too many requests|\b429\b|"
    r"out of quota|model capacity|usage[\s_-]*limit",
    re.I,
)


def is_quota_error(text):
    """Whether an error or final message indicates rate-limit or quota exhaustion."""
    return bool(text and QUOTA_RE.search(str(text)))


def channel(name):
    raise RuntimeError("Antigravity has no built-in bridge for the %s channel" % name)


# --- machine setup (zuuba up) ---------------------------------------------------

def ready():
    """Is Antigravity (CLI, language server, or desktop app) installed?"""
    if _has_cli():
        version = _run(["--version"])
        if version.returncode != 0:
            return [_row("the AI tool", "failed", "Antigravity CLI is installed but will not start: " + _last_line(version))]
        return [_row("the AI tool", "ok", "Antigravity CLI %s" % version.stdout.strip())]
    if _has_ls():
        return [_row("the AI tool", "ok", "Antigravity language server active")]
    if _has_desktop():
        return [_row("the AI tool", "ok", "Antigravity desktop app installed")]
    return [_row("the AI tool", "todo", "Antigravity is not installed (no agy on PATH): install it, then run this again")]


def update(check=False):
    what = "the AI tool's version"
    if not _has_cli():
        return [_row(what, "ok", "Antigravity desktop updates itself")]
    if check:
        return [_row(what, "ok", "Antigravity %s (not updated: check only)" % _run(["--version"]).stdout.strip())]
    return [_row(what, "ok", "Antigravity %s" % _run(["--version"]).stdout.strip())]


def _ensure_manifest(check):
    path = os.path.join(_plugin_dir(), "plugin.json")
    try:
        with open(path, encoding="utf-8") as fh:
            current = json.load(fh)
    except (OSError, ValueError):
        current = None
    if current == PLUGIN_MANIFEST:
        return False
    if not check:
        _save_json(path, PLUGIN_MANIFEST)
    return True


def install_skills(skills, check=False):
    """Install Zuuba's skills as symlinks inside the live Antigravity plugin
    at `$ANTIGRAVITY_CONFIG_DIR/plugins/zuuba/skills/`. Never copies skills and
    never shadows a skill of the user's own."""
    folder = os.path.join(_plugin_dir(), "skills")
    user_skills = os.path.join(_config_dir(), "skills")
    manifest_changed = _ensure_manifest(check)
    rows, linked, made, taken = [], 0, [], []
    for name, source in sorted(skills.items()):
        user_own = os.path.join(user_skills, name)
        if os.path.lexists(user_own):
            taken.append(name)
            continue
        link, source = os.path.join(folder, name), os.path.realpath(source)
        if os.path.islink(link):
            target = os.path.realpath(link)
            if target == source:
                linked += 1
                continue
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
    if made or stale or manifest_changed:
        parts = []
        if made:
            parts.append("%s %d in %s" % ("would link" if check else "linked", len(made), folder))
        if stale:
            parts.append("%s %d that Zuuba no longer ships (%s)"
                         % ("would remove" if check else "removed", len(stale), ", ".join(stale)))
        if manifest_changed and not parts:
            parts.append("%s plugin manifest in %s" % ("would write" if check else "wrote", _plugin_dir()))
        rows.append(_row(what, "would" if check else "changed", "%s; %d were in place" % (", ".join(parts), linked)))
    else:
        rows.append(_row(what, "ok", "%d linked in %s" % (linked, folder)))
    if taken:
        rows.append(_row("skills by the same name", "todo",
                         "%s already holds a skill of your own named %s: Zuuba's was not linked. Rename yours, or "
                         "remove it, then run this again" % (user_skills, ", ".join(taken))))
    return rows


def install_hooks(check=False):
    """Write Zuuba's Antigravity hooks into the plugin root
    (`$ANTIGRAVITY_CONFIG_DIR/plugins/zuuba/hooks.json`), leaving the user's
    own `hooks.json` untouched."""
    what = "the AI tool's hooks"
    with open(os.path.join(HERE, "hooks", "hooks.json"), encoding="utf-8") as fh:
        raw = fh.read()
    wanted = json.loads(raw.replace("/path/to/zuuba", ZUUBA_ROOT))
    path = os.path.join(_plugin_dir(), "hooks.json")
    try:
        with open(path, encoding="utf-8") as fh:
            current = json.load(fh)
    except OSError:
        current = None
    except ValueError:
        return [_row(what, "failed", "%s is not valid JSON; left alone. Mend it, then run this again" % path)]
    manifest_changed = _ensure_manifest(check)
    if current == wanted and not manifest_changed:
        return [_row(what, "ok", "wired in %s" % path)]
    if check:
        return [_row(what, "would", "not wired in %s (would write Zuuba's plugin hooks)" % path)]
    _save_json(path, wanted)
    return [_row(what, "changed", "wired in %s (user hooks untouched)" % path)]


def prepare_channel(name, check=False):
    raise RuntimeError("Antigravity has no built-in bridge for the %s channel" % name)


def link_machines(check=False):
    return [_row("messages between machines", "warn",
                 "Antigravity has no automatic cross-machine session bridge; Zuuba uses the ledger across machines")]


# --- transcripts and spend ------------------------------------------------------

def _parse_transcript_messages(path):
    asked, key, text = None, None, None
    for row in _read_jsonl(path):
        rtype = row.get("type")
        if rtype == "PLANNER_RESPONSE":
            for tc in row.get("tool_calls") or []:
                if isinstance(tc, dict) and tc.get("name") == "ask_question":
                    asked = {"id": tc.get("id"), "questions": (tc.get("args") or {}).get("questions")}
            content = row.get("content")
            if isinstance(content, str) and content.strip():
                key = str(row.get("step_index") or row.get("created_at") or "")
                text = content.strip()
        elif rtype in ("result", "assistant", "message"):
            content = row.get("result") or row.get("text") or row.get("content")
            if isinstance(content, str) and content.strip():
                key = str(row.get("id") or row.get("timestamp") or "")
                text = content.strip()
    if text and not key:
        key = hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16]
    return asked, key, text


def manager_chat_available():
    return _has_cli()


def manager_result(name):
    """The terminal result of this specific chat turn, never a previous reply."""
    entry = _load_registry().get(name) or {}
    if not entry or entry.get("mode") == "ls":
        return {"error": "No local chat turn result is available"}
    rows = _read_jsonl(entry["log"]) if entry.get("log") else []
    for row in reversed(rows):
        if row.get("event") == "result" and isinstance(row.get("result"), dict):
            result = row["result"]
            if result.get("status") == "SUCCESS" and result.get("response"):
                return {"text": result["response"]}
            return {"error": result.get("error") or "The manager turn failed"}
        if row.get("type") == "result" and isinstance(row.get("result"), str):
            return {"text": row["result"]}
    if _pid_alive(entry.get("pid")) and not entry.get("stopped"):
        return {"working": True}
    return {"error": "The manager turn ended without a reply"}


def final_message(session_id):
    for path in (_transcript_path(session_id), _log_for_session(session_id)):
        if path:
            _asked, key, text = _parse_transcript_messages(path)
            if text:
                return key, text
    return None, None


def asking(session_id):
    for path in (_transcript_path(session_id), _log_for_session(session_id)):
        if path:
            asked, _key, text = _parse_transcript_messages(path)
            if asked:
                return {"kind": "question_dialog", "questions": asked.get("questions"), "call_id": asked.get("id")}
            if text:
                return {"kind": "last_message", "text": text[-2000:]}
    return None


def _parse_ts(value):
    try:
        when = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return when if when.tzinfo is not None else None
    except ValueError:
        return None


def _iet(fresh_in, cache_write, cache_read, out_tokens):
    return (fresh_in * WEIGHTS["input"]
            + cache_write * WEIGHTS["cache_write"]
            + cache_read * WEIGHTS["cache_read"]
            + out_tokens * WEIGHTS["output"])


def _add_usage(per_sid, per_model, sid, model, fresh_in, cache_write, cache_read, out_tokens):
    iet = _iet(fresh_in, cache_write, cache_read, out_tokens)
    for bucket, k in ((per_sid, sid or "?"), (per_model, model or "?")):
        acc = bucket.setdefault(k, dict(EMPTY))
        acc["input"] += fresh_in
        acc["cache_write"] += cache_write
        acc["cache_read"] += cache_read
        acc["output"] += out_tokens
        acc["calls"] += 1
        acc["iet"] += iet


def spend(since):
    """({session_id: totals}, {model: totals}) after `since` (aware datetime)."""
    per_sid, per_model, seen = {}, {}, set()
    cutoff = since.timestamp()
    # 1. Antigravity brain transcripts
    for base in _data_dirs():
        pattern = os.path.join(base, "brain", "*", ".system_generated", "logs", "transcript.jsonl")
        for path in glob.glob(pattern):
            try:
                if os.path.getmtime(path) < cutoff:
                    continue
                fh = open(path, encoding="utf-8", errors="replace")
            except OSError:
                continue
            sid = os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(path))))
            with fh:
                for line in fh:
                    if "PLANNER_RESPONSE" not in line:
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if row.get("type") != "PLANNER_RESPONSE":
                        continue
                    when = _parse_ts(row.get("created_at"))
                    if not when or when < since:
                        continue
                    dedupe = (sid, row.get("step_index"), row.get("created_at"))
                    if dedupe in seen:
                        continue
                    seen.add(dedupe)
                    total_in = int(row.get("input_tokens") or 0)
                    cache_read = int(row.get("cache_read_tokens") or 0)
                    cache_write = int(row.get("cache_write_tokens") or 0)
                    fresh_in = max(0, total_in - cache_read)
                    out_tokens = int(row.get("output_tokens") or 0)
                    model = str(row.get("model") or "?")
                    _add_usage(per_sid, per_model, sid, model, fresh_in, cache_write, cache_read, out_tokens)
    # 2. CLI stream-json logs for sessions not covered by brain transcripts
    for entry in _load_registry().values():
        if not isinstance(entry, dict):
            continue
        sid = entry.get("session_id")
        if sid in per_sid:
            continue
        log_path = entry.get("log")
        if not log_path or not os.path.isfile(log_path):
            continue
        try:
            if os.path.getmtime(log_path) < cutoff:
                continue
        except OSError:
            continue
        fallback_model = entry.get("model") or "?"
        for row in _read_jsonl(log_path):
            usage = row.get("usage")
            if not isinstance(usage, dict):
                continue
            when = _parse_ts(row.get("timestamp") or row.get("created_at")) or \
                dt.datetime.fromtimestamp(os.path.getmtime(log_path), dt.timezone.utc)
            if when < since:
                continue
            total_in = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
            cache_read = int(usage.get("cache_read_tokens") or usage.get("cached_input_tokens") or 0)
            cache_write = int(usage.get("cache_write_tokens") or 0)
            fresh_in = max(0, total_in - cache_read)
            out_tokens = int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
            model = str(row.get("model") or fallback_model)
            _add_usage(per_sid, per_model, sid, model, fresh_in, cache_write, cache_read, out_tokens)
    return per_sid, per_model

if __name__ == "__main__" and sys.argv[1:] == ["desktop-hook"]:
    try:
        response = desktop_hook(json.load(sys.stdin))
    except (AttributeError, ValueError, TypeError, OSError, RuntimeError, sqlite3.Error):
        response = {}
    print(json.dumps(response))
