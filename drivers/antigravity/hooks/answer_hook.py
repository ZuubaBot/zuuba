#!/usr/bin/env python3
"""answer_hook: Antigravity PreToolUse (ask_question) and Stop hook for Zuuba delegation.

A thin wrapper over `zuuba answer`. It holds no rules of its own:
- On `PreToolUse` for `ask_question`, forwards the structured questions to
  `zuuba answer --provider antigravity --event dialog`. When Zuuba returns an
  answer, denies the tool call with the answer in `reason` so the session
  continues without interrupting the user.
- On `Stop` (normal completion, not already a continuation), extracts the
  latest assistant response from `transcriptPath` and asks `zuuba answer
  --provider antigravity --event stop`. When Zuuba returns an answer, returns
  `{"decision": "continue", "reason": "..."}`.

Fails open on any error, non-Zuuba checkout, inactive delegation, or recursion
(`ZUUBA_IN_EVAL=1`).
"""

from contextlib import closing
import json
import os
import re
from pathlib import Path
import sqlite3
import subprocess
import sys

ZUUBA = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "..", "bin", "zuuba")


def _parse_questions(args_obj):
    if not isinstance(args_obj, dict):
        return []
    raw = args_obj.get("questions")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return []
    if not isinstance(raw, list):
        return []
    return [q for q in raw if isinstance(q, dict)]


def _last_planner_text(transcript_path):
    if not isinstance(transcript_path, str) or not os.path.isfile(transcript_path):
        return ""
    try:
        with open(transcript_path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 262_144))
            lines = fh.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    start = 0
    for idx in range(len(rows) - 1, -1, -1):
        if rows[idx].get("type") == "USER_INPUT":
            start = idx + 1
            break
    for row in reversed(rows[start:]):
        if row.get("type") == "PLANNER_RESPONSE":
            content = row.get("content")
            if isinstance(content, str) and content.strip():
                return content.strip()
    return ""


# What Zuuba itself told the session (the replies in engine/delegate.py): never the person's words.
ZUUBA_REPLIES = ("Zuuba, for the owner:", "Zuuba, answering for the owner:")


_REQUEST_RE = re.compile(r"^<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.S)


def _owner_words(row):
    """What the person typed in one transcript row, unwrapped, or "" (never Zuuba's own reply)."""
    if not isinstance(row, dict) or row.get("type") != "USER_INPUT" or not isinstance(row.get("content"), str):
        return ""
    if row.get("source", "USER_EXPLICIT") != "USER_EXPLICIT":
        return ""
    text = row["content"].strip()
    wrapped = _REQUEST_RE.match(text)
    if wrapped:
        text = wrapped.group(1).strip()
    return "" if text.startswith(ZUUBA_REPLIES) else text


def _tail_owner_words(transcript_path, owner_words):
    """The last owner row's words, reading back from the end in widening windows until one is found."""
    if not isinstance(transcript_path, str) or not os.path.isfile(transcript_path):
        return ""
    for size in (262_144, 2_097_152, 8_388_608):
        try:
            with open(transcript_path, "rb") as fh:
                fh.seek(0, os.SEEK_END)
                end = fh.tell()
                fh.seek(max(0, end - size))
                lines = fh.read().decode("utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        if end > size:
            lines = lines[1:]   # the first line is cut
        latest = ""
        for line in lines:
            try:
                text = owner_words(json.loads(line))
            except ValueError:
                continue
            if text:
                latest = text
        if latest or end <= size:
            return latest[:1500]
    return ""


def _read_latest(transcript_path):
    """The last thing the person typed, so the decision sees an order given after the first message."""
    return _tail_owner_words(transcript_path, _owner_words)


def _read_task(transcript_path):
    """The first thing the person typed in this conversation, so the decision knows the task."""
    if not isinstance(transcript_path, str) or not os.path.isfile(transcript_path):
        return ""
    try:
        with open(transcript_path, "rb") as fh:
            lines = fh.read(262_144).decode("utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        text = _owner_words(row)
        if text:
            return text[:1500]
    return ""


def _session_title(session_id, transcript_path):
    if not session_id or not isinstance(transcript_path, str):
        return ""
    try:
        target = Path(transcript_path).expanduser()
        if len(target.parents) < 5:
            return ""
        db_path = target.parents[4] / "conversation_summaries.db"
        if not db_path.is_file():
            return ""
        with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True, timeout=0.5)) as db:
            row = db.execute(
                "SELECT title FROM conversation_summaries WHERE conversation_id = ? LIMIT 1",
                (session_id,),
            ).fetchone()
            if row and isinstance(row[0], str) and row[0].strip():
                return row[0].strip()[:120]
    except (OSError, sqlite3.Error, ValueError):
        pass
    return ""


def _call_zuuba(event_kind, session_id, title, cwd, payload):
    cmd = [
        sys.executable, ZUUBA, "answer",
        "--provider", "antigravity",
        "--event", event_kind,
        "--cwd", cwd,
    ]
    if session_id:
        cmd += ["--session-id", session_id]
    if title:
        cmd += ["--title", title]
    wait_override = os.environ.get("ZUUBA_HOOK_WAIT_SECONDS")
    if wait_override:
        try:
            cmd += ["--wait-seconds", str(max(0, int(wait_override)))]
        except ValueError:
            pass
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=1890,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        return json.loads(proc.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _cwd_from_event(event):
    candidates = [event.get("cwd")] + list(event.get("workspacePaths") or [])
    for path in candidates:
        if isinstance(path, str) and path and os.path.isdir(path):
            return path
    return ""


def main():
    if os.environ.get("ZUUBA_IN_EVAL"):
        return
    try:
        event = json.load(sys.stdin)
    except (ValueError, OSError):
        return
    if not isinstance(event, dict):
        return

    event_name = event.get("hookEventName") or ""
    is_stop = event_name == "Stop"
    cwd = _cwd_from_event(event)
    if not cwd:
        if is_stop:
            print("{}")
        return

    session_id = str(event.get("conversationId") or "")
    transcript_path = event.get("transcriptPath") or ""

    if event_name == "PreToolUse":
        tool_call = event.get("toolCall") or {}
        if not isinstance(tool_call, dict) or tool_call.get("name") != "ask_question":
            return
        args_obj = tool_call.get("args") or {}
        questions = _parse_questions(args_obj)
        payload = {"questions": questions} if questions else {"text": json.dumps(args_obj, ensure_ascii=False)}
        task = _read_task(transcript_path)
        if task:
            payload["task"] = task
        latest = _read_latest(transcript_path)
        if latest and latest != task:
            payload["latest"] = latest
        title = _session_title(session_id, transcript_path)
        result = _call_zuuba("dialog", session_id, title, cwd, payload)
        if isinstance(result, dict) and result.get("action") == "answer" and result.get("text"):
            reason = result["text"] + " Proceed using this answer without asking the user again."
            print(json.dumps({"decision": "deny", "reason": reason}))
        return

    if is_stop:
        if event.get("continuationActive"):
            print("{}")
            return
        term = event.get("terminationReason")
        if term not in (None, "", "NO_TOOL_CALL"):
            print("{}")
            return
        text = _last_planner_text(transcript_path)
        if not text:
            print("{}")
            return
        title = _session_title(session_id, transcript_path)
        payload = {"text": text}
        task = _read_task(transcript_path)
        if task:
            payload["task"] = task
        latest = _read_latest(transcript_path)
        if latest and latest != task:
            payload["latest"] = latest
        result = _call_zuuba("stop", session_id, title, cwd, payload)
        if isinstance(result, dict) and result.get("action") == "answer" and result.get("text"):
            print(json.dumps({"decision": "continue", "reason": result["text"]}))
            return
        print("{}")


if __name__ == "__main__":
    main()
