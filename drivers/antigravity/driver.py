"""antigravity: the AI tool driver for Google Antigravity (agy CLI & desktop).

Everything Zuuba knows about Antigravity is in this file: how skills and guard
hooks are installed as one live, zero-copy plugin under
`$ANTIGRAVITY_CONFIG_DIR/plugins/zuuba/`, how background sessions run through
the `agy` CLI (or the local `ConversationService` when present), and how
transcripts and token usage are read from `transcript.jsonl` and `stream-json`
logs. The engine calls the functions listed in drivers/README.md and nothing
else.

Settings (environment):
  ZUUBA_AGY                 the agy binary (default: `agy` on PATH or ~/.local/bin/agy)
  ZUUBA_AGY_INSTALLER       optional shell script overriding the official agy installer (tests)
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
CLI_INSTALL_URL = "https://antigravity.google/cli/install.sh"
OUR_HOOK = re.compile(r"drivers/[^/]+/hooks/|project_hook\.py")

INSTRUCTION_FILES = ("GEMINI.md", "AGENTS.md")

# The model families `agy --model` takes, each with its effort passed as
# `--effort` (or named in a full id such as `gemini-4-neon-high`, which takes no
# `--effort`). Read from `agy models` and the models page on 2026-12-10: Neon is
# the most capable; Hydrogen is the fast everyday model on every plan; Carbon is
# a paid planner. Orchestrator models take no effort at all.
MODELS = ("gemini-4-neon", "gemini-4-carbon", "gemini-4-hydrogen")
# `agy --effort` takes these, depending on the model: Neon and Hydrogen add
# `xhigh`, Carbon stops at `high`. `max` is left out by the founder's decision
# of 2026-12-08: Zuuba never offers it.
EFFORTS = ("low", "medium", "high", "xhigh")
MODEL_EFFORTS = {"gemini-4-neon": EFFORTS, "gemini-4-hydrogen": EFFORTS,
                 "gemini-4-carbon": ("low", "medium", "high")}
# Tier names Zuuba once used for Antigravity, which `agy` refuses as unknown
# models. A profile that still names one keeps working.
MODEL_ALIASES = {"pro": "gemini-4-neon", "flash": "gemini-4-hydrogen", "flash_lite": "gemini-4-hydrogen"}
_EFFORT_ORDER = ("none", "low", "medium", "high", "xhigh", "max")
_EFFORT_SUFFIX = re.compile(r"-(?:%s)$" % "|".join(_EFFORT_ORDER))

# Token-optimized defaults following decision 0040:
# - One model builds (Neon); hard work raises effort (`high`).
# - The fast model (Hydrogen) runs deterministic procedures and log reading.
# - The relay row is unused since decision 0051, kept so profiles naming it stay valid.
DEFAULT_JOBS = {
    "manager": {"model": "gemini-4-neon", "effort": "medium"},
    "plan": {"model": "gemini-4-neon", "effort": "high"},
    "build": {"model": "gemini-4-neon", "effort": "medium"},
    "build_hard": {"model": "gemini-4-neon", "effort": "high"},
    "review": {"model": "gemini-4-neon", "effort": "high"},
    "procedure": {"model": "gemini-4-hydrogen", "effort": "medium"},
    "log_reading": {"model": "gemini-4-hydrogen", "effort": "low"},
    "relay": {"model": "gemini-4-hydrogen"},
    "research": {"model": "gemini-4-neon", "effort": "medium"},
}


def model_args(model, effort=None):
    """The `--model`/`--effort` arguments `agy` accepts for a job's model and effort.

    A legacy tier name becomes its model family. An effort a family does not
    take falls to the highest one it does. A full id that already names its
    effort, or an Orchestrator model, gets no `--effort` (agy refuses both)."""
    model = MODEL_ALIASES.get(model, model)
    args = ["--model", model] if model else []
    if not effort or effort not in _EFFORT_ORDER:
        return args
    if model and (_EFFORT_SUFFIX.search(model) or "orchestrator" in model.lower()):
        return args
    takes = MODEL_EFFORTS.get(model)
    if takes and effort not in takes:
        lower = [e for e in takes if _EFFORT_ORDER.index(e) <= _EFFORT_ORDER.index(effort)]
        effort = lower[-1] if lower else takes[0]
    return args + ["--effort", effort]

PLAYBOOK_PROMPTS = {"manager": "/zuuba run", "relay": "/zuuba relay"}

# Official documentation sources checked when refreshing models, flags and guides.
SOURCES = {
    "sitemap": "https://antigravity.google/llms.txt",
    "models": "https://antigravity.google/docs/models.md",
    "cli": "https://antigravity.google/docs/cli/reference.md",
    "plugins": "https://antigravity.google/docs/plugins.md",
    "hooks": "https://antigravity.google/docs/hooks.md",
    "changelog": "https://antigravity.google/docs/changelog.md",
    "pricing": "https://aistudio.google.com/docs/pricing",
}

# How long a start or resume waits for agy to name the conversation or refuse.
START_WAIT_S = 15

HERE = os.path.dirname(os.path.realpath(__file__))
ZUUBA_ROOT = os.path.dirname(os.path.dirname(HERE))

PLUGIN_MANIFEST = {
    "name": "zuuba",
    "displayName": "Zuuba",
    "version": "1.0.0",
    "description": "Zuuba engineering manager playbooks and guard hooks.",
}

# Gemini token weights relative to a fresh input token, read from the Gemini
# Developer API pricing page on 2026-12-07, for the Gemini 4 models Antigravity
# defaults to (Gemini 3.1 Pro, enterprise-only, may price output higher). Gemini
# 4 caches implicitly, with no write charge. A cache read differs by model: looked up by the model's id
# (first matching prefix in CACHE_READ_BY_MODEL; the Gemini 3.x models are
# 0.1x), else WEIGHTS["cache_read"].
WEIGHTS = {"input": 1.0, "cache_write": 1.0, "cache_read": 0.05, "output": 5.0}
CACHE_READ_BY_MODEL = (("gemini-3", 0.1),)
EMPTY = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "calls": 0, "iet": 0.0}


def _cache_read_weight(model):
    model = str(model or "")
    for prefix, weight in CACHE_READ_BY_MODEL:
        if model.startswith(prefix):
            return weight
    return WEIGHTS["cache_read"]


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
    found = shutil.which("agy")
    if found:
        return found
    local = os.path.expanduser("~/.local/bin/agy")
    if os.path.isfile(local) and os.access(local, os.X_OK):
        return local
    return "agy"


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


def _failure(log_path):
    """Why an agy run failed, from its stream log: the error of a result that
    was not a success. None while it runs, after a success, or with no log."""
    if not log_path:
        return None
    for row in reversed(_read_jsonl(log_path, tail_bytes=64_000)):
        result = row.get("result") if row.get("event") == "result" else None
        if isinstance(result, dict):
            if result.get("status") in (None, "SUCCESS"):
                return None
            return str(result.get("error") or result.get("status"))[:400]
    return None


def _log_text(log_path):
    try:
        with open(log_path, encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()[:400]
    except OSError:
        return ""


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
    cmd = ["lsof", "-w", "-a", "-nP", "+c", "0", "-Fpcn", "-c", "language_server", "-c", "agy", "-c", "Antigravity"]
    if presence.is_dir():
        cmd.extend(["+d", str(presence)])
    cmd.append(str(index))
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError("could not check Antigravity's open conversations") from error
    # lsof exits 1 without diagnostics when a filtered name or path has no match.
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


def _unquote_arg(value):
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        try:
            decoded = json.loads(text)
            if isinstance(decoded, str):
                text = decoded.strip()
        except ValueError:
            pass
    return text or None


def _parse_questions(args):
    if not isinstance(args, dict):
        return []
    raw = args.get("questions")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return []
    if not isinstance(raw, list):
        return []
    return [q for q in raw if isinstance(q, dict)]


def _open_ro(path, timeout=3.0):
    """Open an existing SQLite DB read-only, falling back to immutable=1 only on
    open/readonly errors when a cleanly checkpointed WAL DB has no sidecar files."""
    if not path.is_file():
        raise sqlite3.OperationalError("database file does not exist")
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=timeout)
    try:
        db.execute("PRAGMA busy_timeout = %d" % int(timeout * 1000))
        db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
        return db
    except sqlite3.OperationalError as exc:
        db.close()
        msg = str(exc).lower()
        open_err = "unable to open" in msg or "readonly" in msg
        has_sidecar = any(path.with_name(path.name + suf).exists() for suf in ("-wal", "-shm", "-journal"))
        if not open_err or has_sidecar:
            raise
        db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=timeout)
        try:
            db.execute("PRAGMA busy_timeout = %d" % int(timeout * 1000))
            return db
        except sqlite3.Error:
            db.close()
            raise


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
            with closing(_open_ro(index, timeout=3.0)) as db:
                for sid, title, uris, status, background in db.execute(query, (online, *opened)):
                    for uri in json.loads(uris):
                        url = urlsplit(uri)
                        if url.scheme != "file" or url.netloc not in ("", "localhost") or not url.path.startswith("/"):
                            continue
                        path = os.path.realpath(unquote(url.path))
                        if any(os.path.commonpath((path, root)) == root for root in roots):
                            working = background or status == "CASCADE_RUN_STATUS_RUNNING"
                            state = "working" if working else "idle"
                            waiting_for = None
                            tpath = _desktop_log(sid, str(index.parent))
                            if tpath and tpath.is_file():
                                asked, _key, _text = _parse_transcript_messages(str(tpath))
                                if asked:
                                    state = "waiting"
                                    waiting_for = "question"
                            entry = {"name": title or sid[:8], "session_id": sid,
                                     "state": state, "cwd": path, "kind": "interactive",
                                     "desktop_store": str(index.parent)}
                            if waiting_for:
                                entry["waiting_for"] = waiting_for
                            rows.append(entry)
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
    if path and path.is_file():
        rows = _read_jsonl(str(path))
        start_idx = 0
        for i in range(len(rows) - 1, -1, -1):
            if rows[i].get("type") == "USER_INPUT":
                start_idx = i + 1
                break
        turn_rows = rows[start_idx:]
        asked, pending_results = None, 0
        latest_update, latest_update_at = None, None
        for row in turn_rows:
            rtype = row.get("type")
            if rtype == "PLANNER_RESPONSE":
                asked = None
                pending_results = 0
                tool_calls = [c for c in (row.get("tool_calls") or []) if isinstance(c, dict)]
                step = row.get("step_index")
                fallback_id = str(step) if step is not None else str(row.get("created_at") or "")
                for call in tool_calls:
                    cname = call.get("name")
                    if cname == "ask_question":
                        qs = _parse_questions(call.get("args"))
                        qtext = next((q.get("question").strip() for q in qs
                                      if isinstance(q.get("question"), str) and q.get("question").strip()), None)
                        if qtext:
                            asked = {
                                "summary": ("Asked: " + qtext)[:600],
                                "updated_at": row.get("created_at"),
                                "call_id": call.get("id") or fallback_id,
                            }
                            pending_results = len(tool_calls)
                    elif cname == "update_focus":
                        args = call.get("args")
                        focus = _unquote_arg(args.get("focus")) if isinstance(args, dict) else None
                        if focus:
                            latest_update, latest_update_at = focus[:600], row.get("created_at")
                content = row.get("content")
                if isinstance(content, str) and content.strip():
                    latest_update, latest_update_at = content.strip()[:600], row.get("created_at")
            elif rtype == "GENERIC" and asked is not None:
                pending_results -= 1
                body = row.get("content") if isinstance(row.get("content"), str) else ""
                if pending_results <= 0 or "\nA1:" in body or body.startswith("A1:"):
                    asked = None
                    pending_results = 0
        if asked:
            return {"summary": asked["summary"], "updated_at": asked["updated_at"]}
        if latest_update:
            return {"summary": latest_update, "updated_at": latest_update_at}
    return {"summary": None}


def desktop_turn_status(session):
    """Best-effort current or terminal turn status and summary for a desktop session."""
    sid = session.get("session_id")
    store = session.get("desktop_store")
    if store:
        path = _desktop_log(sid, store)
    elif isinstance(sid, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", sid):
        found = _transcript_path(sid)
        path = Path(found) if found else None
    else:
        path = None
    status = "unknown"
    if store and store in {os.path.realpath(folder) for folder in _data_dirs()}:
        index = Path(store) / "conversation_summaries.db"
        if index.is_file():
            try:
                with closing(_open_ro(index, timeout=3.0)) as db:
                    row = db.execute(
                        "SELECT status, not_fully_idle, killed FROM conversation_summaries WHERE conversation_id = ?",
                        (sid,),
                    ).fetchone()
                    if row:
                        cstatus, bg, killed = row
                        if killed:
                            status = "interrupted"
                        elif bg or cstatus == "CASCADE_RUN_STATUS_RUNNING":
                            status = "working"
                        else:
                            status = "completed"
            except sqlite3.Error:
                pass
    if not path or not path.is_file():
        return {"status": status, "summary": None, "updated_at": None, "key": None}
    asked, key, text = _parse_transcript_messages(str(path))
    updated_at = None
    for row in reversed(_read_jsonl(str(path))):
        if row.get("created_at"):
            updated_at = row.get("created_at")
            break
    if asked and status != "interrupted":
        qs = asked.get("questions") or []
        qtext = next((q.get("question").strip() for q in qs
                      if isinstance(q, dict) and isinstance(q.get("question"), str) and q.get("question").strip()), None)
        return {
            "status": "waiting",
            "summary": ("Asked: " + qtext)[:600] if qtext else None,
            "updated_at": asked.get("created_at") or updated_at,
            "key": asked.get("id") or key,
        }
    if status == "unknown" and text:
        status = "completed"
    return {
        "status": status,
        "summary": text[:600] if text else None,
        "updated_at": updated_at,
        "key": key,
    }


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


def desktop_unavailable(session, action):
    """Why `action` cannot reach this desktop session now, in the owner's words.

    Antigravity has no way in to a question dialog that is showing (ask_question
    blocks its turn, and no hook runs until it returns) or to a conversation
    whose turn has ended: only the app itself or Antigravity Remote Control can
    answer those. Read from the hooks and Remote Control pages on 2026-12-10."""
    state = session.get("state")
    if state == "waiting":
        return ("it is showing a question, and Antigravity gives no way to answer one from outside the app. "
                "Answer it in Antigravity there, or through Antigravity Remote Control.")
    if state != "working":
        return ("its turn has ended, and Antigravity gives no way to message an idle conversation from outside "
                "the app. Reply in Antigravity there, or through Antigravity Remote Control.")
    if action not in ("send", "stop"):
        return "Antigravity offers only send and stop for a desktop session."
    request = _desktop_request(session)
    if request["ok"]:
        return None
    return request["detail"] + " Reply in Antigravity there, or through Antigravity Remote Control."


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
        # A run agy refused or broke off is over, not a finished turn: say why.
        error = _failure(entry.get("log")) if state == "idle" and mode == "cli" else None
        if error:
            state = "ended"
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
            "error": error,
            "run": os.path.basename(entry.get("log") or "") if error else None,
        })
    if changed:
        _save_registry(reg)
    return found


def start(name, prompt, cwd, model, effort=None, channel=None, advisor=None):
    """Start a background Antigravity session via `agy` CLI or ConversationService."""
    if channel:
        return {"ok": False, "error": "Antigravity has no built-in bridge for the %s channel" % channel,
                "output": "", "short_id": None}
    try:
        os.makedirs(_state_dir(), exist_ok=True)
    except OSError as e:
        return {"ok": False, "unstarted": True, "error": "could not create Antigravity session dir: %s" % e,
                "output": "", "short_id": None}
    if _has_cli():
        provisional = uuid.uuid4().hex
        short = provisional[:8]
        safe = re.sub(r"[^a-zA-Z0-9._-]", "_", name)
        log_path = os.path.join(_state_dir(), "%s-%s.jsonl" % (safe, short))
        cmd = [binary(), "-p", prompt, "--output-format", "stream-json", "--dangerously-skip-permissions"]
        cmd += model_args(model, effort)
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

        # agy takes about two seconds to name the conversation or refuse the
        # model; wait for one or the other so a refusal fails the start itself.
        real_id = None
        deadline = time.monotonic() + START_WAIT_S
        while time.monotonic() < deadline:
            real_id = _session_id_from_log(log_path)
            if real_id:
                break
            if proc.poll() is not None:
                break
            time.sleep(0.05)

        if proc.poll() not in (None, 0) and not real_id:
            err_text = _failure(log_path) or _log_text(log_path) or "exit %d" % proc.returncode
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
            "model": MODEL_ALIASES.get(model, model),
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


def can_resume_session(session_id):
    """Whether `agy --resume <session_id>` can continue this conversation from the CLI store."""
    if not _has_cli() or not isinstance(session_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", session_id):
        return False
    cli_store = os.path.realpath(os.path.expanduser("~/.gemini/antigravity-cli"))
    for base in _data_dirs():
        real = os.path.realpath(base)
        if real == cli_store or os.path.basename(real).endswith("-cli"):
            candidate = os.path.join(real, "brain", session_id, ".system_generated", "logs", "transcript.jsonl")
            if os.path.isfile(candidate):
                return True
    return False


def resume(session_id, name, message, cwd, model=None, effort=None, advisor=None):
    """Continue a stopped Antigravity CLI session."""
    if not _has_cli():
        return {"ok": False, "error": "Antigravity CLI (`agy`) is required to resume a stopped background session"}
    try:
        os.makedirs(_state_dir(), exist_ok=True)
    except OSError as e:
        return {"ok": False, "unstarted": True, "error": "could not create Antigravity session dir: %s" % e}
    safe = re.sub(r"[^a-zA-Z0-9._-]", "_", name)
    log_path = os.path.join(_state_dir(), "%s-%s-resume-%d.jsonl" % (safe, session_id[:8], int(time.time())))
    cmd = [binary(), "--resume", session_id, "-p", message, "--output-format", "stream-json",
           "--dangerously-skip-permissions"]
    cmd += model_args(model, effort)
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

    deadline = time.monotonic() + START_WAIT_S
    while time.monotonic() < deadline and proc.poll() is None and not _session_id_from_log(log_path):
        time.sleep(0.05)
    if proc.poll() not in (None, 0):
        err_text = _failure(log_path) or _log_text(log_path) or "exit %d" % proc.returncode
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


def evaluate(prompt, cwd, model=None, effort=None, timeout=45):
    """Run one single-turn evaluation via `agy -p` and return {"ok", "text", "error", "quota"}."""
    if not _has_cli():
        return {"ok": False, "text": None, "error": "Antigravity CLI (`agy`) is not installed", "quota": False}
    cmd = [binary(), "-p", prompt, "--output-format", "json", "--disable-slash-commands"]
    cmd += model_args(model, effort)
    if cwd:
        cmd += ["--add-dir", os.path.realpath(cwd)]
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
    text = None
    if raw_out:
        try:
            data = json.loads(raw_out)
            if isinstance(data, dict):
                if isinstance(data.get("response"), str):
                    text = data["response"]
                elif isinstance(data.get("result"), dict):
                    res = data["result"]
                    if res.get("status") not in (None, "SUCCESS") and res.get("error"):
                        err = str(res["error"])[:400]
                        return {"ok": False, "text": None, "error": err, "quota": is_quota_error(err)}
                    if isinstance(res.get("response"), str):
                        text = res["response"]
                elif isinstance(data.get("result"), str):
                    text = data["result"]
        except ValueError:
            for line in reversed(raw_out.splitlines()):
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    if row.get("event") == "result" and isinstance(row.get("result"), dict):
                        res = row["result"]
                        if isinstance(res.get("response"), str):
                            text = res["response"]
                            break
                    if row.get("type") == "result" and isinstance(row.get("result"), str):
                        text = row["result"]
                        break
            if text is None:
                text = raw_out
    if not text:
        return {"ok": False, "text": None, "error": "empty evaluation response", "quota": False}
    if is_quota_error(text) and len(text) < 300:
        return {"ok": False, "text": None, "error": text[:400], "quota": True}
    return {"ok": True, "text": text, "error": None, "quota": False}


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


def ensure_worker_ready(check=False):
    """Ensure Antigravity can spawn headless background workers via the `agy`
    CLI (ephemeral session language-server env vars are not available to the
    background manager or job runner). Installs `agy` when missing."""
    what = "the AI tool's CLI"
    if _has_cli():
        version = _run(["--version"])
        if version.returncode != 0:
            return [_row(what, "failed", "Antigravity CLI is installed but will not start: " + _last_line(version))]
        return [_row(what, "ok", "Antigravity CLI %s (%s)" % (version.stdout.strip(), binary()))]
    if check:
        return [_row(what, "would", "Antigravity CLI (agy) is not installed (needed for headless workers/failover; "
                                    "would install via %s)" % CLI_INSTALL_URL)]
    installer = os.environ.get("ZUUBA_AGY_INSTALLER")
    if installer:
        cmd = ["/bin/sh", installer]
    elif shutil.which("curl") and shutil.which("bash"):
        cmd = ["bash", "-c", "curl -fsSL %s | bash" % CLI_INSTALL_URL]
    else:
        return [_row(what, "todo", "Antigravity CLI (agy) is missing and curl/bash are unavailable: "
                                   "install it from %s, then run this again" % CLI_INSTALL_URL)]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        return [_row(what, "warn", "could not install Antigravity CLI automatically (%s); headless failover needs "
                                   "`agy` — run: curl -fsSL %s | bash" % (e, CLI_INSTALL_URL))]
    if p.returncode == 0 and _has_cli():
        version = _run(["--version"])
        ver = version.stdout.strip() if version.returncode == 0 else "installed"
        return [_row(what, "changed", "installed Antigravity CLI (%s) at %s; run `agy` once if not yet signed in"
                                      % (ver, binary()))]
    return [_row(what, "warn", "could not install Antigravity CLI automatically (%s); headless failover needs "
                               "`agy` — run: curl -fsSL %s | bash" % (_last_line(p), CLI_INSTALL_URL))]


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


def _matches_tool(matcher, tool_name):
    if matcher in (None, "", "*"):
        return True
    try:
        return bool(re.fullmatch(str(matcher), tool_name))
    except re.error:
        return str(matcher) == tool_name


def project_skills(checkout):
    """Project-local skills stored in Antigravity's native workspace roots."""
    found = {}
    for rel in (os.path.join(".agents", "skills"), os.path.join(".agent", "skills")):
        folder = os.path.join(checkout, rel)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if name in found or name.startswith("."):
                continue
            skill_dir = os.path.join(folder, name)
            if os.path.isfile(os.path.join(skill_dir, "SKILL.md")):
                found[name] = os.path.realpath(skill_dir)
    return found


def project_shell_hooks(checkout):
    """Shell-command (`run_command`) hooks declared in Antigravity workspace configs."""
    found, seen = [], set()
    for rel in (os.path.join(".agents", "hooks.json"), os.path.join(".agent", "hooks.json")):
        path = os.path.join(checkout, rel)
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        for spec in data.values():
            if not isinstance(spec, dict) or spec.get("enabled") is False:
                continue
            for event in ("PreToolUse", "PostToolUse"):
                groups = spec.get(event)
                if not isinstance(groups, list):
                    continue
                for group in groups:
                    if not isinstance(group, dict) or not _matches_tool(group.get("matcher"), "run_command"):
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


def _project_plugin_dir(slug):
    safe = re.sub(r"[^a-z0-9._-]", "-", str(slug or "project").lower()).strip("-") or "project"
    return os.path.join(_config_dir(), "plugins", "zuuba-project-%s" % safe)


def _project_manifest(slug):
    safe = re.sub(r"[^a-z0-9._-]", "-", str(slug or "project").lower()).strip("-") or "project"
    return {
        "name": "zuuba-project-%s" % safe,
        "displayName": "Zuuba (%s)" % slug,
        "version": "1.0.0",
        "description": "Project skills and adapted shell hooks synced by Zuuba for %s." % slug,
    }


def _ensure_project_manifest(slug, check):
    pdir = _project_plugin_dir(slug)
    path = os.path.join(pdir, "plugin.json")
    wanted = _project_manifest(slug)
    try:
        with open(path, encoding="utf-8") as fh:
            current = json.load(fh)
    except (OSError, ValueError):
        current = None
    if current == wanted:
        return False
    if not check:
        _save_json(path, wanted)
    return True


def _prune_empty_project_plugin(slug):
    pdir = _project_plugin_dir(slug)
    if not os.path.isdir(pdir):
        return
    skills_dir = os.path.join(pdir, "skills")
    has_skills = os.path.isdir(skills_dir) and any(os.listdir(skills_dir))
    has_hooks = os.path.isfile(os.path.join(pdir, "hooks.json"))
    if not has_skills and not has_hooks:
        shutil.rmtree(pdir, ignore_errors=True)


def sync_project_skills(slug, checkout, skills, check=False):
    """Expose non-native project-local skills in a dedicated per-project
    Antigravity plugin (`~/.gemini/config/plugins/zuuba-project-<slug>/skills/`)."""
    native = project_skills(checkout)
    wanted = {name: os.path.realpath(src) for name, src in sorted(skills.items()) if name not in native}
    pdir = _project_plugin_dir(slug)
    folder = os.path.join(pdir, "skills")
    user_skills = os.path.join(_config_dir(), "skills")
    existing = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    stale = [n for n in existing if n not in wanted and os.path.islink(os.path.join(folder, n))]
    if not wanted and not stale:
        return []
    manifest_changed = _ensure_project_manifest(slug, check) if wanted else False
    linked, made, taken = 0, [], []
    for name, source in wanted.items():
        if os.path.lexists(os.path.join(user_skills, name)):
            taken.append(name)
            continue
        link = os.path.join(folder, name)
        if os.path.islink(link) and os.path.realpath(link) == source:
            linked += 1
            continue
        if os.path.lexists(link) and not os.path.islink(link):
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
        if not wanted and os.path.isdir(folder) and not os.listdir(folder):
            os.rmdir(folder)
        _prune_empty_project_plugin(slug)
    what = "the project's skills"
    rows = []
    if made or stale or manifest_changed:
        parts = []
        if made:
            parts.append("%s %d in %s" % ("would link" if check else "linked", len(made), folder))
        if stale:
            parts.append("%s %d removed from project" % ("would remove" if check else "removed", len(stale)))
        if manifest_changed and not parts:
            parts.append("%s plugin manifest in %s" % ("would write" if check else "wrote", pdir))
        rows.append(_row(what, "would" if check else "changed", "%s; %d were in place" % (", ".join(parts), linked)))
    elif linked:
        rows.append(_row(what, "ok", "%d linked in %s" % (linked, folder)))
    if taken:
        rows.append(_row("project skills by the same name", "warn",
                         "%s already holds %s: project copy not linked" % (user_skills, ", ".join(taken))))
    return rows


def sync_project_hooks(slug, checkout, shell_hooks, check=False):
    """Adapt non-native project shell hooks for Antigravity via `project_hook.py`
    inside `~/.gemini/config/plugins/zuuba-project-<slug>/`, scoped to `checkout`
    and its git worktrees."""
    native_cmds = {(h["event"], h["command"]) for h in project_shell_hooks(checkout)}
    grouped = {}
    for item in shell_hooks or []:
        event, cmd = item.get("event"), item.get("command")
        if event not in ("PreToolUse", "PostToolUse") or not isinstance(cmd, str) or not cmd.strip():
            continue
        if (event, cmd) in native_cmds:
            continue
        bucket = grouped.setdefault(event, [])
        if cmd not in bucket:
            bucket.append(cmd)
    pdir = _project_plugin_dir(slug)
    hooks_path = os.path.join(pdir, "hooks.json")
    cfg_path = os.path.join(pdir, "project_hooks.json")
    what = "the project's shell hooks"
    if not grouped:
        if not (os.path.exists(hooks_path) or os.path.exists(cfg_path)):
            return []
        if check:
            return [_row(what, "would", "would remove stale adapted hooks in %s" % pdir)]
        for p in (hooks_path, cfg_path):
            if os.path.exists(p):
                os.unlink(p)
        _prune_empty_project_plugin(slug)
        return [_row(what, "changed", "removed stale adapted hooks in %s" % pdir)]
    adapter = os.path.join(HERE, "hooks", "project_hook.py")
    wanted_cfg = {"checkout": os.path.realpath(checkout), "hooks": grouped}
    adapter_cmd = '"%s" --config "%s"' % (adapter, cfg_path)
    hook_spec = {}
    for event in ("PreToolUse", "PostToolUse"):
        if event in grouped:
            hook_spec[event] = [{
                "matcher": "run_command",
                "hooks": [{"type": "command", "command": adapter_cmd, "timeout": 60}],
            }]
    wanted_hooks = {"zuuba-project-shell-hooks": hook_spec}
    try:
        with open(cfg_path, encoding="utf-8") as fh:
            cur_cfg = json.load(fh)
    except (OSError, ValueError):
        cur_cfg = None
    try:
        with open(hooks_path, encoding="utf-8") as fh:
            cur_hooks = json.load(fh)
    except (OSError, ValueError):
        cur_hooks = None
    manifest_changed = _ensure_project_manifest(slug, check)
    total = sum(len(v) for v in grouped.values())
    if cur_cfg == wanted_cfg and cur_hooks == wanted_hooks and not manifest_changed:
        return [_row(what, "ok", "%d adapted in %s" % (total, hooks_path))]
    if check:
        return [_row(what, "would", "would adapt %d in %s" % (total, hooks_path))]
    _save_json(cfg_path, wanted_cfg)
    _save_json(hooks_path, wanted_hooks)
    return [_row(what, "changed", "adapted %d in %s" % (total, hooks_path))]


def prepare_channel(name, check=False):
    raise RuntimeError("Antigravity has no built-in bridge for the %s channel" % name)


def link_machines(check=False):
    return [_row("messages between machines", "warn",
                 "Antigravity has no automatic cross-machine session bridge; Zuuba uses the ledger across machines")]


# --- transcripts and spend ------------------------------------------------------

def _parse_transcript_messages(path):
    asked, pending_results, key, text = None, 0, None, None
    for row in _read_jsonl(path):
        rtype = row.get("type")
        if rtype == "PLANNER_RESPONSE":
            asked = None
            pending_results = 0
            tool_calls = [tc for tc in (row.get("tool_calls") or []) if isinstance(tc, dict)]
            for tc in tool_calls:
                if tc.get("name") == "ask_question":
                    qs = _parse_questions(tc.get("args"))
                    if qs:
                        step = row.get("step_index")
                        step_id = str(step) if step is not None else str(row.get("created_at") or "")
                        asked = {
                            "id": tc.get("id") or ("step:" + step_id),
                            "questions": qs,
                            "created_at": row.get("created_at"),
                        }
                        pending_results = len(tool_calls)
            content = row.get("content")
            if isinstance(content, str) and content.strip():
                step = row.get("step_index")
                key = str(step) if step is not None else str(row.get("created_at") or "")
                text = content.strip()
        elif rtype == "USER_INPUT":
            asked = None
            pending_results = 0
        elif rtype == "GENERIC" and asked is not None:
            pending_results -= 1
            body = row.get("content") if isinstance(row.get("content"), str) else ""
            if pending_results <= 0 or "\nA1:" in body or body.startswith("A1:"):
                asked = None
                pending_results = 0
        elif rtype in ("result", "assistant", "message"):
            asked = None
            pending_results = 0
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


def _iet(fresh_in, cache_write, cache_read, out_tokens, model=None):
    return (fresh_in * WEIGHTS["input"]
            + cache_write * WEIGHTS["cache_write"]
            + cache_read * _cache_read_weight(model)
            + out_tokens * WEIGHTS["output"])


def _add_usage(per_sid, per_model, sid, model, fresh_in, cache_write, cache_read, out_tokens):
    iet = _iet(fresh_in, cache_write, cache_read, out_tokens, model)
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
