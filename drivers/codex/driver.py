"""codex: the AI tool driver for OpenAI Codex CLI.

Everything Zuuba knows about Codex is in this file: how `codex exec` starts,
tracks, resumes and stops background sessions, where Codex keeps rollout
transcripts and usage counters, how skills and hooks are installed into
`$CODEX_HOME`, and the models and reasoning efforts Codex takes. The engine
calls the functions listed in drivers/README.md and nothing else.

Settings (environment):
  ZUUBA_CODEX         the codex binary (default: `codex` on PATH, or the
                      bundled Codex CLI inside ChatGPT.app / Codex.app when
                      `$CODEX_HOME` already exists on this machine)
  CODEX_HOME          Codex's own setting for its config, skills, hooks and
                      sessions (default ~/.codex)
  ZUUBA_CODEX_SESSIONS  where rollout transcripts live (default $CODEX_HOME/sessions)
"""

import datetime as dt
import fcntl
import glob
import hashlib
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import tempfile
import time
import uuid
from contextlib import closing
from pathlib import Path

NAME = "codex"

APP_BINS = (
    "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex",
    "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex",
    "/Applications/Codex.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex",
    "/Applications/Codex.app/Contents/Resources/codex-cli/bin/codex",
    "/Applications/Codex.app/Contents/Resources/codex",
    "/opt/homebrew/bin/codex",
    "/usr/local/bin/codex",
)

INSTRUCTION_FILES = ("AGENTS.md",)

# Models and reasoning efforts verified from codex-cli 0.173.0-alpha.4.1
# (`~/.codex/models_cache.json`) and the models page on 2026-12-07. GPT-6 Luna
# takes every effort but `ultra`.
MODELS = ("gpt-6.2-astra", "gpt-6.2-sol", "gpt-6-astra", "gpt-6.1-sol", "gpt-6.1-terra", "gpt-6-luna")
# `max` is left out by the founder's decision of 2026-12-08: Zuuba never offers it.
EFFORTS = ("low", "medium", "high", "xhigh", "ultra")

# Token-optimized defaults following decision 0040:
# - One model builds (`gpt-6.2-sol`); hard work raises effort (`xhigh`).
# - Top reasoning model (`gpt-6.2-astra`) is reserved for planning and review.
# - Fast affordable tier (`gpt-6-luna`) handles log reading (medium).
# - The relay row is unused since decision 0051, kept so profiles naming it stay valid.
DEFAULT_JOBS = {
    "manager": {"model": "gpt-6.2-sol", "effort": "medium"},
    "plan": {"model": "gpt-6.2-astra", "effort": "high"},
    "build": {"model": "gpt-6.2-sol", "effort": "high"},
    "build_hard": {"model": "gpt-6.2-sol", "effort": "xhigh"},
    "review": {"model": "gpt-6.2-astra", "effort": "high"},
    "procedure": {"model": "gpt-6.2-sol", "effort": "medium"},
    "log_reading": {"model": "gpt-6-luna", "effort": "medium"},
    "relay": {"model": "gpt-6-luna", "effort": "low"},
    "research": {"model": "gpt-6.2-sol", "effort": "high"},
}

PLAYBOOK_PROMPTS = {"manager": "/zuuba run", "relay": "/zuuba relay"}

# Official documentation sources checked when refreshing models, flags and guides.
SOURCES = {
    "models": "https://learn.chatgpt.com/docs/models",
    "cli": "https://learn.chatgpt.com/docs/developer-commands?surface=cli",
    "hooks": "https://learn.chatgpt.com/docs/hooks",
    "changelog": "https://learn.chatgpt.com/docs/changelog",
    "pricing": "https://developers.openai.com/api/docs/pricing",
}

HERE = os.path.dirname(os.path.realpath(__file__))
ZUUBA_ROOT = os.path.dirname(os.path.dirname(HERE))
OUR_HOOK = re.compile(r"/drivers/codex/hooks/[a-z_]+\.py")

# OpenAI token weights relative to a fresh input token, short context (up to
# 272K input), read from the pricing page on 2026-12-07. A cache write is
# counted at the 30-minute rate (the 12-hour one is 2.5x; usage does not say
# which). A cache read differs by model: looked up by the model's id (first
# matching prefix in CACHE_READ_BY_MODEL), else WEIGHTS["cache_read"].
WEIGHTS = {"input": 1.0, "cache_write": 1.25, "cache_read": 0.05, "output": 5.0}
# Every GPT-6 model (`gpt-6-…`) is 0.1x; every GPT-6.1 and 6.2 model 0.05x.
CACHE_READ_BY_MODEL = (("gpt-6-", 0.1),)
EMPTY = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "calls": 0, "iet": 0.0}


def _cache_read_weight(model):
    model = str(model or "")
    for prefix, weight in CACHE_READ_BY_MODEL:
        if model.startswith(prefix):
            return weight
    return WEIGHTS["cache_read"]


def _config_dir():
    return os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")


def _sessions_dir():
    return os.environ.get("ZUUBA_CODEX_SESSIONS") or os.path.join(_config_dir(), "sessions")


def _state_dir():
    return os.path.join(_config_dir(), "zuuba-sessions")


def _registry_path():
    return os.path.join(_state_dir(), "registry.json")


def local_models():
    """Visible model slugs and supported reasoning efforts from Codex's local
    model cache (`$CODEX_HOME/models_cache.json`), or None when absent."""
    path = os.path.join(_config_dir(), "models_cache.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    models = data.get("models") if isinstance(data, dict) else data
    if not isinstance(models, list):
        return None
    found = []
    for m in models:
        if not isinstance(m, dict) or m.get("visibility") != "list":
            continue
        levels = m.get("supported_reasoning_levels") or []
        efforts = [e.get("effort") for e in levels if isinstance(e, dict) and e.get("effort")] if isinstance(levels, list) else []
        found.append({
            "slug": m.get("slug") or m.get("id") or m.get("name"),
            "default_effort": m.get("default_reasoning_level"),
            "efforts": efforts,
        })
    return found


def binary():
    override = os.environ.get("ZUUBA_CODEX")
    if override:
        return override
    on_path = shutil.which("codex")
    if on_path:
        return on_path
    local = os.path.expanduser("~/.local/bin/codex")
    if os.path.isfile(local) and os.access(local, os.X_OK):
        return local
    # Only fall back to macOS app bundles / system paths when Codex is already
    # configured in this HOME (auth or config present, not just an empty folder),
    # so sealed tests with a fresh temporary HOME never reach the host app.
    cfg = _config_dir()
    if os.path.isdir(cfg) and any(
        os.path.exists(os.path.join(cfg, marker))
        for marker in ("auth.json", "config.toml", "models_cache.json", "state_5.sqlite")
    ):
        for candidate in APP_BINS:
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
    return "codex"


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


def _save_registry(data):
    path = _registry_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.zuuba-%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)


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


def _thread_id_from_log(log_path):
    if not log_path or not os.path.isfile(log_path):
        return None
    for row in _read_jsonl(log_path, tail_bytes=64_000):
        if row.get("type") == "thread.started":
            tid = row.get("thread_id") or row.get("session_id")
            if tid:
                return str(tid)
        if row.get("type") == "session_meta":
            tid = (row.get("payload") or {}).get("id")
            if tid:
                return str(tid)
    return None


def _rollout_path(session_id):
    if not session_id:
        return None
    hits = glob.glob(os.path.join(_sessions_dir(), "**", "*%s*.jsonl" % session_id), recursive=True)
    if hits:
        return sorted(hits)[-1]
    return None


def _log_for_session(session_id):
    for entry in _load_registry().values():
        if isinstance(entry, dict) and entry.get("session_id") == session_id:
            log = entry.get("log")
            if log and os.path.isfile(log):
                return log
    return None


# --- sessions -------------------------------------------------------------------

def _writer_active(path):
    # Codex keeps the filename after exit. Only a writer holding its exclusive
    # lock is evidence that the thread is still loaded.
    try:
        with path.open("rb") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
    except FileNotFoundError:
        pass
    return False


def _ms_to_iso(ms):
    if not isinstance(ms, (int, float)) or isinstance(ms, bool) or ms <= 0:
        return None
    sec = ms / 1000.0 if ms > 10_000_000_000 else float(ms)
    try:
        return dt.datetime.fromtimestamp(sec, dt.timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _latest_turn_item(db, sid, require_in_progress=True):
    """Latest visible assistant message or plan from a thread's latest turn."""
    turn_cols = {row[1] for row in db.execute("PRAGMA table_info(thread_turns)").fetchall()}
    if "turn_id" not in turn_cols:
        return None
    item_cols = {row[1] for row in db.execute("PRAGMA table_info(thread_items)").fetchall()}
    if not item_cols:
        return None
    ts_expr = "i.created_at_ms" if "created_at_ms" in item_cols else "NULL"
    status_filter = "AND t.status='inProgress'" if require_in_progress else ""
    row = db.execute(f"""
        WITH current_turn AS (
            SELECT turn_id, status, rollout_ordinal FROM thread_turns WHERE thread_id=?
            ORDER BY rollout_ordinal DESC LIMIT 1
        ), updates AS (
            SELECT i.rollout_ordinal, t.turn_id, t.status, {ts_expr} AS ts,
                nullif(trim(coalesce(
                    json_extract(i.item_json, '$.questions[0].title'),
                    json_extract(i.item_json, '$.questions[0].question'),
                    ''
                )), '') AS question_text,
                json_extract(i.item_json, '$.questions') AS questions_json,
                coalesce(
                    nullif(trim(coalesce(
                        json_extract(i.item_json, '$.questions[0].title'),
                        json_extract(i.item_json, '$.questions[0].question'),
                        ''
                    )), ''),
                    trim(json_extract(i.item_json, '$.text'))
                ) AS visible
            FROM thread_items i JOIN current_turn t ON i.turn_id=t.turn_id
            WHERE i.thread_id=? {status_filter}
              AND i.item_type IN ('agentMessage', 'plan')
              AND json_extract(i.item_json, '$.type')=i.item_type
              AND coalesce(json_extract(i.item_json, '$.moderation.moderated'), 0)=0
              AND json_extract(i.item_json, '$.moderation.display') IS NULL
              AND coalesce(json_extract(i.item_json, '$.phase'), 'commentary')
                  IN ('commentary', 'partial_answer', 'final_answer')
        )
        SELECT substr(visible, 1, 600), turn_id, status, ts, question_text, questions_json, rollout_ordinal
        FROM updates WHERE visible IS NOT NULL AND visible<>''
        ORDER BY rollout_ordinal DESC LIMIT 1
    """, (sid, sid)).fetchone()
    if not row:
        return None
    return {
        "summary": row[0],
        "turn_id": row[1],
        "turn_status": row[2],
        "updated_at": _ms_to_iso(row[3]),
        "question_text": row[4],
        "questions_json": row[5],
        "rollout_ordinal": row[6],
    }


def _open_ro(path, timeout=3.0):
    """Open an existing SQLite DB read-only. If a cleanly checkpointed WAL DB
    has no sidecar files on disk, SQLite refuses ?mode=ro because it cannot
    create -shm; fall back to immutable=1 only on open/readonly errors when
    no -wal/-shm/-journal sidecar exists."""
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
    """Working desktop chats in this project's trees, from local metadata only."""
    home = Path(_config_dir()).resolve()
    roots = [os.path.realpath(tree) for tree in trees]
    locks = home / "thread-writer-locks"
    try:
        writers = [path.stem for path in locks.iterdir() if path.suffix == ".lock" and _writer_active(path)]
    except FileNotFoundError:
        return []
    if not writers:
        return []

    rows = []
    state_path = home / "state_5.sqlite"
    history_path = home / "thread_history_1.sqlite"
    try:
        with closing(_open_ro(state_path)) as sdb, closing(_open_ro(history_path)) as hdb:
            for sid in sorted(writers):
                info = sdb.execute(
                    "SELECT cwd, name FROM threads WHERE id=? AND archived=0 AND thread_source='user' "
                    "AND originator='Codex Desktop'", (sid,)).fetchone()
                if not info or not info[0]:
                    continue
                cwd = os.path.realpath(info[0])
                if not any(os.path.commonpath([cwd, root]) == root for root in roots):
                    continue
                turn = hdb.execute(
                    "SELECT status FROM thread_turns WHERE thread_id=? ORDER BY rollout_ordinal DESC LIMIT 1",
                    (sid,),
                ).fetchone()
                if not turn or turn[0] != "inProgress":
                    continue
                state = "working"
                waiting_for = None
                try:
                    latest = _latest_turn_item(hdb, sid, require_in_progress=True)
                except sqlite3.Error:
                    latest = None
                if latest and latest.get("question_text"):
                    state = "waiting"
                    waiting_for = "question"
                entry = dict(name=info[1] or "Codex chat " + sid[:8], session_id=sid,
                             state=state, cwd=cwd, kind="interactive")
                if waiting_for:
                    entry["waiting_for"] = waiting_for
                rows.append(entry)
    except sqlite3.Error as exc:
        raise RuntimeError("Codex desktop session metadata is unavailable") from exc
    return rows


def desktop_progress(session):
    """Latest visible update from the current turn of a freshly resolved desktop chat."""
    sid = session["session_id"]
    history = Path(_config_dir()).resolve() / "thread_history_1.sqlite"
    try:
        with closing(_open_ro(history)) as db:
            latest = _latest_turn_item(db, sid, require_in_progress=True)
    except sqlite3.Error as exc:
        raise RuntimeError("Codex desktop progress is unavailable") from exc
    if not latest:
        return {"summary": None}
    out = {"summary": latest["summary"]}
    if latest.get("updated_at"):
        out["updated_at"] = latest["updated_at"]
    return out


def desktop_turn_status(session):
    """Latest turn outcome and visible summary for a Codex desktop thread."""
    sid = session.get("session_id")
    if not sid:
        return {"status": "unknown", "summary": None, "updated_at": None, "key": None}
    history = Path(_config_dir()).resolve() / "thread_history_1.sqlite"
    if not history.is_file():
        key, text = final_message(sid)
        return {"status": "completed" if text else "unknown", "summary": text[:600] if text else None,
                "updated_at": None, "key": key}
    try:
        with closing(_open_ro(history)) as db:
            turn_cols = {row[1] for row in db.execute("PRAGMA table_info(thread_turns)").fetchall()}
            ts_col = "completed_at" if "completed_at" in turn_cols else "NULL"
            tid_col = "turn_id" if "turn_id" in turn_cols else "rollout_ordinal"
            trow = db.execute(
                f"SELECT status, {tid_col}, {ts_col} FROM thread_turns WHERE thread_id=? "
                "ORDER BY rollout_ordinal DESC LIMIT 1",
                (sid,),
            ).fetchone()
            latest = _latest_turn_item(db, sid, require_in_progress=False)
    except sqlite3.Error:
        key, text = final_message(sid)
        return {"status": "completed" if text else "unknown", "summary": text[:600] if text else None,
                "updated_at": None, "key": key}
    if not trow:
        key, text = final_message(sid)
        return {"status": "completed" if text else "unknown", "summary": text[:600] if text else None,
                "updated_at": None, "key": key}
    raw_status, turn_key, completed_at = trow
    if raw_status == "inProgress":
        status = "waiting" if (latest and latest.get("question_text")) else "working"
    elif raw_status in ("completed", "failed", "interrupted"):
        status = raw_status
    else:
        status = "completed"
    summary = latest["summary"] if latest else None
    updated_at = (latest.get("updated_at") if latest else None) or _ms_to_iso(completed_at)
    key = str(turn_key) if turn_key is not None else None
    if not summary:
        fkey, ftext = final_message(sid)
        if ftext:
            summary = ftext[:600]
            key = key or fkey
    return {"status": status, "summary": summary, "updated_at": updated_at, "key": key}


def desktop_actions(session):
    """Only advertise the exact-thread queue command when the installed CLI offers it."""
    try:
        result = subprocess.run([binary(), "queue", "--help"], text=True, capture_output=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode == 0 and "--thread" in result.stdout and "--message" in result.stdout:
        return ["send"]
    return []


def desktop_control(session, action, message):
    """Queue one instruction in the owner's chat, even while its current turn runs."""
    if action != "send" or not isinstance(message, str) or not message.strip():
        return {"ok": False, "detail": "Choose send and supply a message for this Codex chat."}
    sid = session["session_id"]
    try:
        if str(uuid.UUID(sid)) != sid:
            raise ValueError("invalid UUID")
    except (TypeError, ValueError, AttributeError):
        return {"ok": False, "detail": "Codex requires an exact session UUID."}
    if not any(row["session_id"] == sid and row["cwd"] == session["cwd"]
               for row in external_sessions([session["cwd"]])):
        return {"ok": False, "detail": "This Codex chat is no longer active in that workspace."}
    try:
        result = subprocess.run([binary(), "queue", "--thread", sid, "--message=" + message],
                                text=True, capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, "detail": "Queue delivery is unconfirmed. Check the chat before sending again."}
    if result.returncode:
        return {"ok": False, "detail": "Codex did not confirm queue delivery. Check the chat before sending again."}
    return {"ok": True, "detail": "Codex queued the message for this chat."}


def sessions():
    """Every Codex session Zuuba started on this machine, in the engine's terms."""
    reg = _load_registry()
    changed = False
    found = []
    for name, entry in sorted(reg.items()):
        if not isinstance(entry, dict):
            continue
        sid = entry.get("session_id")
        if entry.get("provisional_id") and entry.get("log"):
            real_id = _thread_id_from_log(entry["log"])
            if real_id and real_id != sid:
                sid = real_id
                entry["session_id"] = real_id
                entry["short_id"] = real_id[:8]
                entry["provisional_id"] = False
                changed = True
        pid = entry.get("pid")
        alive = _pid_alive(pid)
        if entry.get("stopped"):
            state = "ended"
        elif alive:
            state = "working"
        else:
            state = "idle"
        found.append({
            "name": str(entry.get("name") or name),
            "session_id": sid,
            "short_id": entry.get("short_id") or (sid[:8] if sid else None),
            "state": state,
            "waiting_for": None,
            "cwd": entry.get("cwd"),
            "started_at": entry.get("started_at"),
            "pid": pid if alive else None,
            "kind": entry.get("kind") or "bg",
        })
    if changed:
        _save_registry(reg)
    return found


def _sandbox_args(cwd):
    """Config overrides granting Codex workers and backup turns network access
    plus write access to the repo, its git common dir, and Zuuba state dirs."""
    writable = []
    seen = set()

    def add_write(path):
        if not path:
            return
        real = os.path.realpath(path)
        if real not in seen:
            seen.add(real)
            writable.append(real)

    if cwd:
        add_write(cwd)
        try:
            res = subprocess.run(["git", "-C", cwd, "rev-parse", "--git-common-dir"],
                                 capture_output=True, text=True, timeout=3)
            if res.returncode == 0 and res.stdout.strip():
                common = res.stdout.strip()
                if not os.path.isabs(common):
                    common = os.path.join(cwd, common)
                add_write(common)
        except (OSError, subprocess.TimeoutExpired):
            pass
    zuuba_home = os.environ.get("ZUUBA_HOME")
    if zuuba_home:
        add_write(zuuba_home)
    else:
        default_home = os.path.expanduser("~/.zuuba")
        proj_home = os.path.join(default_home, os.path.basename(os.path.realpath(cwd))) if cwd else None
        if proj_home and os.path.isdir(proj_home):
            add_write(proj_home)
        elif os.path.isdir(default_home):
            add_write(default_home)
    add_write(_state_dir())

    entries = ['":root"="read"']
    for path in writable:
        entries.append('%s="write"' % json.dumps(path, ensure_ascii=False))
    entries.extend(['":slash_tmp"="write"', '":tmpdir"="write"'])
    fs_table = "{" + ",".join(entries) + "}"
    return [
        "-c", "sandbox_workspace_write.network_access=true",
        "-c", 'default_permissions="zuuba"',
        "-c", "permissions.zuuba.filesystem=" + fs_table,
        "-c", "permissions.zuuba.network.enabled=true",
    ]


def start(name, prompt, cwd, model, effort=None, channel=None, advisor=None):
    """Start a background Codex worker via `codex exec --json`."""
    if channel:
        return {"ok": False, "error": "Codex has no built-in bridge for the %s channel" % channel,
                "output": "", "short_id": None}
    bin_path = binary()
    try:
        os.makedirs(_state_dir(), exist_ok=True)
    except OSError as e:
        return {"ok": False, "unstarted": True, "error": "could not create Codex session dir: %s" % e,
                "output": "", "short_id": None}
    provisional = uuid.uuid4().hex
    short = provisional[:8]
    safe = re.sub(r"[^a-zA-Z0-9._-]", "_", name)
    log_path = os.path.join(_state_dir(), "%s-%s.jsonl" % (safe, short))
    # Run without the workspace-write Seatbelt sandbox so backup manager turns
    # and workers can spawn sibling AI tools, start container runtimes, and run
    # full project checks (matching Claude Code's autonomous worker execution).
    cmd = [bin_path, "exec", "--json", "-m", model, "--dangerously-bypass-approvals-and-sandbox", "-C", cwd]
    if effort:
        cmd += ["-c", 'model_reasoning_effort="%s"' % effort]
    cmd += ["--", prompt]
    try:
        log_fh = open(log_path, "wb")
    except OSError as e:
        return {"ok": False, "unstarted": True, "error": "could not open session log: %s" % e, "output": "", "short_id": None}
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=log_fh, stderr=subprocess.STDOUT,
                                start_new_session=True)
    except OSError as e:
        log_fh.close()
        return {"ok": False, "unstarted": True, "error": "codex exec failed: %s" % e, "output": "", "short_id": None}
    log_fh.close()

    # Wait briefly for Codex to emit thread.started (or fail fast on bad args).
    real_id = None
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        real_id = _thread_id_from_log(log_path)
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
        return {"ok": False, "unstarted": is_quota_error(err_text), "error": "codex exec failed: " + err_text, "output": err_text[:300], "short_id": None}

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
        "kind": "bg",
        "stopped": False,
        "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    _save_registry(reg)
    return {"ok": True, "error": None, "output": "started pid %d" % proc.pid, "short_id": short}


def resume(session_id, name, message, cwd, model=None, effort=None, advisor=None):
    """Continue a stopped Codex session with `codex exec resume`."""
    bin_path = binary()
    try:
        os.makedirs(_state_dir(), exist_ok=True)
    except OSError as e:
        return {"ok": False, "unstarted": True, "error": "could not create Codex session dir: %s" % e}
    safe = re.sub(r"[^a-zA-Z0-9._-]", "_", name)
    log_path = os.path.join(_state_dir(), "%s-%s-resume-%d.jsonl" % (safe, session_id[:8], int(time.time())))
    cmd = [bin_path, "exec", "resume", session_id, "--json", "--dangerously-bypass-approvals-and-sandbox"]
    if model:
        cmd += ["-m", model]
    if effort:
        cmd += ["-c", 'model_reasoning_effort="%s"' % effort]
    cmd += ["--", message]
    try:
        log_fh = open(log_path, "wb")
    except OSError as e:
        return {"ok": False, "unstarted": True, "error": "could not open resume log: %s" % e}
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=log_fh, stderr=subprocess.STDOUT,
                                start_new_session=True)
    except OSError as e:
        log_fh.close()
        return {"ok": False, "unstarted": True, "error": "codex exec resume failed: %s" % e}
    log_fh.close()

    time.sleep(0.1)
    if proc.poll() not in (None, 0):
        try:
            err_text = open(log_path, encoding="utf-8", errors="replace").read().strip()[:400]
        except OSError:
            err_text = "exit %d" % proc.returncode
        return {"ok": False, "error": "codex exec resume failed: " + err_text}

    reg = _load_registry()
    entry = reg.get(name) or {"name": name, "session_id": session_id, "short_id": session_id[:8], "cwd": cwd, "kind": "bg"}
    entry.update(pid=proc.pid, log=log_path, stopped=False, provisional_id=False)
    if model:
        entry["model"] = model
    if effort:
        entry["effort"] = effort
    reg[name] = entry
    _save_registry(reg)
    return {"ok": True, "error": None}


def stop(target):
    """Stop a tracked Codex session by name, short id or session id."""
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
    """Run one read-only evaluation turn and return {"ok", "text", "error", "quota"}."""
    if not shutil.which(binary()):
        return {"ok": False, "text": None, "error": "Codex CLI is not installed", "quota": False}
    cmd = [binary(), "exec", "--json", "-s", "read-only"]
    if cwd:
        cmd += ["-C", cwd]
    if model:
        cmd += ["-m", model]
    if effort:
        cmd += ["-c", 'model_reasoning_effort="%s"' % effort]
    cmd += ["--", prompt]
    env = dict(os.environ, ZUUBA_IN_EVAL="1")
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "text": None, "error": str(e), "quota": False}
    text, failed = "", None
    for line in (p.stdout or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        kind = row.get("type")
        if kind == "item.completed":
            item = row.get("item") or {}
            if item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                text = item["text"]
        elif kind == "turn.failed":
            err = row.get("error") or {}
            failed = err.get("message", "") if isinstance(err, dict) else str(err)
    if failed:
        return {"ok": False, "text": None, "error": failed[:400], "quota": is_quota_error(failed)}
    if p.returncode != 0:
        err = ((p.stderr or "").strip() or (p.stdout or "").strip() or ("exit %d" % p.returncode))[:400]
        return {"ok": False, "text": None, "error": err, "quota": is_quota_error(err)}
    if not text:
        return {"ok": False, "text": None, "error": "empty evaluation response", "quota": False}
    if is_quota_error(text) and len(text) < 300:
        return {"ok": False, "text": None, "error": text[:400], "quota": True}
    return {"ok": True, "text": text, "error": None, "quota": False}


PROBE_PROMPT = "Reply with exactly OK."


def probe(model=None, effort=None, timeout=60):
    """Is Codex answering on `model` right now? One minimal read-only turn at
    low effort, outside any repository, saving no rollout (`--ephemeral`).
    {"ok", "quota", "error", "resets_at"}; Codex states no machine-readable reset time."""
    if not shutil.which(binary()):
        return {"ok": False, "quota": False, "error": "Codex CLI is not installed", "resets_at": None}
    cmd = [binary(), "exec", "--json", "--ephemeral", "--skip-git-repo-check", "-s", "read-only"]
    if model:
        cmd += ["-m", model]
    cmd += ["-c", 'model_reasoning_effort="%s"' % (effort or "low"), "--", PROBE_PROMPT]
    env = dict(os.environ, ZUUBA_IN_EVAL="1")
    try:
        p = subprocess.run(cmd, cwd=tempfile.gettempdir(), env=env, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "quota": False, "error": str(e)[:400], "resets_at": None}
    text, failed = "", None
    for line in (p.stdout or "").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        if row.get("type") == "item.completed":
            item = row.get("item") or {}
            if item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                text = item["text"]
        elif row.get("type") == "turn.failed":
            # Only a failed turn fails the probe; an error event the turn recovers from does not.
            err = row.get("error")
            failed = (err.get("message") if isinstance(err, dict) else str(err)) or "turn failed"
        elif row.get("type") == "turn.completed":
            failed = None
    if failed or p.returncode != 0:
        err = (failed or (p.stderr or "").strip() or (p.stdout or "").strip() or ("exit %d" % p.returncode))[:400]
    elif not text:
        err = "empty probe response"
    elif is_quota_error(text) and len(text) < 300:
        err = text[:400]
    else:
        return {"ok": True, "quota": False, "error": None, "resets_at": None}
    return {"ok": False, "quota": is_quota_error(err), "error": err, "resets_at": None}


def playbook_prompt(role):
    return PLAYBOOK_PROMPTS[role]


def watch_hint(name):
    return "codex resume %s" % name


QUOTA_RE = re.compile(
    r"rate[\s_-]*limit|usage[\s_-]*limit|quota[\s_-]*exceeded|insufficient_quota|too many requests|\b429\b|"
    r"hit your usage limit|out of credits|billing hard limit|try again at",
    re.I,
)


def is_quota_error(text):
    """Whether an error or final message indicates rate-limit or quota exhaustion."""
    return bool(text and QUOTA_RE.search(str(text)))


def channel(name):
    raise RuntimeError("Codex has no built-in bridge for the %s channel" % name)


# --- machine setup (zuuba up) ---------------------------------------------------

def ready():
    """Is Codex CLI installed and signed in?"""
    try:
        version = _run(["--version"])
    except OSError:
        return [_row("the AI tool", "todo", "Codex CLI is not installed (no codex on PATH): install it, then run this again")]
    if version.returncode != 0:
        return [_row("the AI tool", "failed", "Codex CLI is installed but will not start: " + _last_line(version))]
    if _run(["login", "status"]).returncode != 0:
        return [_row("the AI tool", "todo", "Codex %s is not signed in: run codex login, then run this again"
                     % version.stdout.strip())]
    return [_row("the AI tool", "ok", "Codex %s, signed in" % version.stdout.strip())]


def ensure_worker_ready(check=False):
    return ready()


def update(check=False):
    what = "the AI tool's version"
    if check:
        return [_row(what, "ok", "Codex %s (not updated: check only)" % _run(["--version"]).stdout.strip())]
    p = _run(["update"])
    if p.returncode != 0:
        return [_row(what, "warn", "Codex did not update (%s); carried on with the version installed" % _last_line(p))]
    return [_row(what, "ok", _last_line(p))]


def install_skills(skills, check=False):
    """Symlink Zuuba's skills into `$CODEX_HOME/skills/` without copying them.
    Leaves user-owned skills and `.system` untouched."""
    folder = os.path.join(_config_dir(), "skills")
    rows, linked, made, taken = [], 0, [], []
    for name, source in sorted(skills.items()):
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
        if name.startswith("."):
            continue
        link = os.path.join(folder, name)
        if name not in skills and os.path.islink(link) and \
                os.path.realpath(link).startswith((os.path.join(ZUUBA_ROOT, "hats") + os.sep,
                                                   os.path.join(ZUUBA_ROOT, "playbooks") + os.sep)):
            stale.append(name)
            if not check:
                os.unlink(link)
    what = "the manager's skill and the playbooks"
    if made or stale:
        said = ", ".join(x for x in (
            "%s %d in %s" % ("would link" if check else "linked", len(made), folder) if made else "",
            "%s %d that Zuuba no longer ships (%s)" % ("would remove" if check else "removed", len(stale), ", ".join(stale))
            if stale else "") if x)
        rows.append(_row(what, "would" if check else "changed", "%s; %d were in place" % (said, linked)))
    else:
        rows.append(_row(what, "ok", "%d linked in %s" % (linked, folder)))
    if taken:
        rows.append(_row("skills by the same name", "todo",
                         "%s already holds a skill of your own named %s: Zuuba's was not linked. Rename yours, or "
                         "remove it, then run this again" % (folder, ", ".join(taken))))
    return rows


def _hooks_file():
    path = os.path.join(_config_dir(), "hooks.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError:
        return path, {}
    except ValueError:
        return path, None
    return path, data if isinstance(data, dict) else None


def _save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.zuuba-%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    if os.path.exists(path):
        shutil.copymode(path, tmp)
    os.replace(tmp, path)


def install_hooks(check=False):
    """Merge Zuuba's Codex hooks into `$CODEX_HOME/hooks.json`, preserving all
    other hooks."""
    what = "the AI tool's hooks"
    with open(os.path.join(HERE, "hooks", "hooks.json"), encoding="utf-8") as fh:
        wanted = json.load(fh)["hooks"]
    for groups in wanted.values():
        for group in groups:
            for hook in group["hooks"]:
                hook["command"] = hook["command"].replace("/path/to/zuuba", ZUUBA_ROOT)
    path, data = _hooks_file()
    if data is None:
        return [_row(what, "failed", "%s is not valid JSON; left alone. Mend it, then run this again" % path)]
    have = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}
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
                    continue
                group = dict(group, hooks=hooks)
            kept.append(group)
        if kept or not groups:
            merged[event] = kept
    for event, groups in wanted.items():
        merged[event] = list(merged.get(event) or []) + groups
    data["hooks"] = merged
    _save_json(path, data)
    return [_row(what, "changed", "wired in %s (every other hook left as it was)" % path)]


def _matches_tool(matcher, tool_name):
    if matcher in (None, "", "*"):
        return True
    try:
        return bool(re.fullmatch(str(matcher), tool_name))
    except re.error:
        return str(matcher) == tool_name


def project_skills(checkout):
    """Project-local skills stored in Codex's native workspace roots."""
    found = {}
    for rel in (os.path.join(".codex", "skills"), os.path.join(".agents", "skills")):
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
    """Shell-command (`Bash`) hooks declared in `<checkout>/.codex/hooks.json`."""
    found, seen = [], set()
    path = os.path.join(checkout, ".codex", "hooks.json")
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
    """Symlink non-native project-local skills into `$CODEX_HOME/skills/`,
    pruning only stale symlinks pointing into `checkout`."""
    native = project_skills(checkout)
    wanted = {name: os.path.realpath(src) for name, src in sorted(skills.items()) if name not in native}
    folder = os.path.join(_config_dir(), "skills")
    prefix = os.path.realpath(checkout) + os.sep
    stale = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if name.startswith("."):
            continue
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
    """Codex loads `.codex/hooks.json` natively per checkout; global hooks are
    not mutated with project-specific hooks."""
    return []


def prepare_channel(name, check=False):
    raise RuntimeError("Codex has no built-in bridge for the %s channel" % name)


def link_machines(check=False):
    return [_row("messages between machines", "warn",
                 "Codex has no automatic cross-machine session bridge; Zuuba uses the ledger across machines")]


# --- transcripts and spend ------------------------------------------------------

def _extract_last_assistant_text(path):
    key, text = None, None
    for row in _read_jsonl(path):
        rtype = row.get("type")
        # Rollout format (`~/.codex/sessions/**/rollout-*.jsonl`)
        if rtype == "response_item":
            payload = row.get("payload") or {}
            if payload.get("type") == "message" and payload.get("role") == "assistant":
                parts = []
                for item in payload.get("content") or []:
                    if isinstance(item, dict) and item.get("text"):
                        parts.append(str(item["text"]))
                said = "\n".join(p for p in parts if p.strip()).strip()
                if said:
                    key = payload.get("id") or row.get("timestamp")
                    text = said
        # `codex exec --json` stream format
        elif rtype == "item.completed":
            item = row.get("item") or {}
            if item.get("type") in ("agent_message", "message") and item.get("text"):
                said = str(item["text"]).strip()
                if said:
                    key = item.get("id") or row.get("timestamp")
                    text = said
    if not text:
        return None, None
    return str(key or hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16]), text


def manager_chat_available():
    return bool(shutil.which(binary()))


def manager_result(name):
    """The terminal result of this specific chat turn, never a previous reply."""
    entry = _load_registry().get(name) or {}
    if not entry or entry.get("mode") == "ls":
        return {"error": "No local chat turn result is available"}
    rows = _read_jsonl(entry["log"]) if entry.get("log") else []
    text = ""
    for row in rows:
        kind = row.get("type")
        if kind == "item.completed":
            item = row.get("item") or {}
            if item.get("type") == "agent_message":
                text = item.get("text") or ""
        elif kind == "turn.failed":
            error = row.get("error") or {}
            return {"error": error.get("message", "") if isinstance(error, dict) else str(error)}
        elif kind == "turn.completed" and text:
            return {"text": text}
    if _pid_alive(entry.get("pid")) and not entry.get("stopped"):
        return {"working": True}
    return {"error": "The manager turn ended without a reply"}


def final_message(session_id):
    for path in (_rollout_path(session_id), _log_for_session(session_id)):
        if path:
            key, text = _extract_last_assistant_text(path)
            if text:
                return key, text
    return None, None


def asking(session_id):
    history = Path(_config_dir()).resolve() / "thread_history_1.sqlite"
    if session_id and history.is_file():
        try:
            with closing(_open_ro(history)) as db:
                latest = _latest_turn_item(db, session_id, require_in_progress=True)
            if latest and latest.get("question_text"):
                questions = None
                if latest.get("questions_json"):
                    try:
                        parsed = json.loads(latest["questions_json"])
                        if isinstance(parsed, list):
                            questions = parsed
                    except ValueError:
                        pass
                ordinal = latest.get("rollout_ordinal")
                return {
                    "kind": "question_dialog",
                    "questions": questions or [{"question": latest["question_text"]}],
                    "call_id": "%s:%s" % (latest.get("turn_id") or "", "" if ordinal is None else ordinal),
                }
        except sqlite3.Error:
            pass
    _key, text = final_message(session_id)
    if text:
        return {"kind": "last_message", "text": text[-2000:]}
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


def _parse_ts(value):
    try:
        when = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return when if when.tzinfo is not None else None
    except ValueError:
        return None


def spend(since):
    """({session_id: totals}, {model: totals}) after `since` (aware datetime)."""
    per_sid, per_model, seen = {}, {}, set()
    cutoff = since.timestamp()
    # 1. Codex rollout transcripts (`~/.codex/sessions/**/*.jsonl`)
    for path in glob.glob(os.path.join(_sessions_dir(), "**", "*.jsonl"), recursive=True):
        try:
            if os.path.getmtime(path) < cutoff:
                continue
            fh = open(path, encoding="utf-8", errors="replace")
        except OSError:
            continue
        sid, model = None, None
        with fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                rtype = row.get("type")
                payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
                if rtype == "session_meta" and payload.get("id"):
                    sid = str(payload["id"])
                elif rtype == "turn_context" and payload.get("model"):
                    model = str(payload["model"])
                elif rtype == "event_msg" and payload.get("type") == "token_count":
                    when = _parse_ts(row.get("timestamp"))
                    if not when or when < since:
                        continue
                    info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
                    usage = info.get("last_token_usage")
                    if not isinstance(usage, dict):
                        continue
                    tot = info.get("total_token_usage") or {}
                    dedupe = (sid, row.get("timestamp"), tot.get("total_tokens"))
                    if dedupe in seen:
                        continue
                    seen.add(dedupe)
                    total_in = int(usage.get("input_tokens") or 0)
                    cache_read = int(usage.get("cached_input_tokens") or 0)
                    cache_write = int(usage.get("cache_write_input_tokens") or 0)
                    fresh_in = max(0, total_in - cache_read)
                    out_tokens = int(usage.get("output_tokens") or 0)
                    _add_usage(per_sid, per_model, sid, model, fresh_in, cache_write, cache_read, out_tokens)
    # 2. Exec logs for sessions that did not write a rollout file (e.g. stand-ins)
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
        model = entry.get("model") or "?"
        for row in _read_jsonl(log_path):
            if row.get("type") != "turn.completed":
                continue
            usage = row.get("usage")
            if not isinstance(usage, dict):
                continue
            when = _parse_ts(row.get("timestamp")) or dt.datetime.fromtimestamp(os.path.getmtime(log_path), dt.timezone.utc)
            if when < since:
                continue
            total_in = int(usage.get("input_tokens") or 0)
            cache_read = int(usage.get("cached_input_tokens") or 0)
            cache_write = int(usage.get("cache_write_input_tokens") or 0)
            fresh_in = max(0, total_in - cache_read)
            out_tokens = int(usage.get("output_tokens") or 0)
            _add_usage(per_sid, per_model, sid, model, fresh_in, cache_write, cache_read, out_tokens)
    return per_sid, per_model
