#!/usr/bin/env python3
"""answer_hook: Codex PreToolUse (request_user_input) and Stop hook for Zuuba delegation.

A thin wrapper over `zuuba answer`. It holds no rules of its own:
- On `PreToolUse` for `request_user_input`, forwards the structured questions to
  `zuuba answer --provider codex --event dialog`. When Zuuba returns an answer,
  writes the answer to stderr and exits 2 so Codex proceeds without waiting on
  the user.
- On `Stop` (when `stop_hook_active` is false), forwards the last assistant
  message to `zuuba answer --provider codex --event stop`. When Zuuba returns
  an answer, returns `{"decision": "block", "reason": "..."}`.

Fails open on any error, non-Zuuba checkout, inactive delegation, or recursion
(`ZUUBA_IN_EVAL=1`).
"""

import json
import os
import subprocess
import sys

ZUUBA = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "..", "bin", "zuuba")


def _extract_content_text(content, kinds=("output_text", "text")):
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") in kinds and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "\n".join(parts).strip()
    return ""


def _injected(text):
    """What the tool itself puts in the user's place: environment and instruction files."""
    return text.lstrip().startswith(("<", "# AGENTS.md"))


def _last_assistant_text(transcript_path):
    if not isinstance(transcript_path, str) or not os.path.isfile(transcript_path):
        return ""
    try:
        with open(transcript_path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 262_144))
            lines = fh.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    last_text = ""
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        rtype = row.get("type")
        if rtype == "item.completed":
            item = row.get("item") or {}
            if isinstance(item, dict) and item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                if item["text"].strip():
                    last_text = item["text"].strip()
        elif rtype == "event_msg":
            payload = row.get("payload") or {}
            if isinstance(payload, dict) and payload.get("type") == "agent_message":
                msg = payload.get("message") or payload.get("text")
                if isinstance(msg, str) and msg.strip():
                    last_text = msg.strip()
        elif rtype == "response_item":
            payload = row.get("payload") or {}
            if isinstance(payload, dict) and payload.get("role") == "assistant":
                text = _extract_content_text(payload.get("content"))
                if text:
                    last_text = text
    return last_text


def _read_latest(transcript_path):
    """The last thing the person typed, so the decision sees an order given after the first message."""
    if not isinstance(transcript_path, str) or not os.path.isfile(transcript_path):
        return ""
    try:
        with open(transcript_path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 262_144))
            lines = fh.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    latest = ""
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        payload = row.get("payload") if isinstance(row, dict) else None
        if not isinstance(payload, dict):
            continue
        text = ""
        if payload.get("type") == "user_message" and isinstance(payload.get("message"), str):
            text = payload["message"].strip()
        elif payload.get("type") == "message" and payload.get("role") == "user":
            text = _extract_content_text(payload.get("content"), ("input_text", "text"))
        if text and not _injected(text):
            latest = text
    return latest[:1500]


def _read_task(transcript_path):
    """The first thing the person typed in this conversation, so the decision knows the task."""
    if not isinstance(transcript_path, str) or not os.path.isfile(transcript_path):
        return ""
    try:
        with open(transcript_path, "rb") as fh:
            lines = fh.read(262_144).decode("utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    fallback = ""
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        payload = row.get("payload") if isinstance(row, dict) else None
        if not isinstance(payload, dict):
            continue
        if payload.get("type") == "user_message" and isinstance(payload.get("message"), str):
            text = payload["message"].strip()
            if text and not _injected(text):
                return text[:1500]
        if not fallback and payload.get("type") == "message" and payload.get("role") == "user":
            # The rollout records what the person typed as `input_text` blocks.
            text = _extract_content_text(payload.get("content"), ("input_text", "text"))
            if text and not _injected(text):
                fallback = text[:1500]
    return fallback


def _call_zuuba(event_kind, session_id, title, cwd, payload):
    cmd = [
        sys.executable, ZUUBA, "answer",
        "--provider", "codex",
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


def main():
    if os.environ.get("ZUUBA_IN_EVAL"):
        return
    try:
        event = json.load(sys.stdin)
    except (ValueError, OSError):
        return
    if not isinstance(event, dict):
        return

    event_name = event.get("hook_event_name") or ""
    cwd = event.get("cwd") or os.getcwd()
    if not isinstance(cwd, str) or not os.path.isdir(cwd):
        return

    session_id = str(event.get("session_id") or event.get("thread_id") or "")
    title = str(event.get("session_name") or event.get("title") or "")

    if event_name == "PreToolUse":
        if event.get("tool_name") != "request_user_input":
            return
        tool_input = event.get("tool_input") or {}
        if not isinstance(tool_input, dict):
            return
        questions = tool_input.get("questions")
        payload = {"questions": questions} if isinstance(questions, list) and questions else {
            "text": json.dumps(tool_input, ensure_ascii=False)
        }
        task = _read_task(event.get("transcript_path") or "")
        if task:
            payload["task"] = task
        latest = _read_latest(event.get("transcript_path") or "")
        if latest and latest != task:
            payload["latest"] = latest
        result = _call_zuuba("dialog", session_id, title, cwd, payload)
        if isinstance(result, dict) and result.get("action") == "answer" and result.get("text"):
            reason = result["text"] + " Proceed using this answer without asking the user again."
            sys.stderr.write(reason + "\n")
            sys.exit(2)
        return

    if event_name == "Stop":
        if event.get("stop_hook_active"):
            return
        text = event.get("last_assistant_message")
        if not isinstance(text, str) or not text.strip():
            text = _last_assistant_text(event.get("transcript_path") or "")
        if not text or not text.strip():
            return
        payload = {"text": text.strip()}
        task = _read_task(event.get("transcript_path") or "")
        if task:
            payload["task"] = task
        latest = _read_latest(event.get("transcript_path") or "")
        if latest and latest != task:
            payload["latest"] = latest
        result = _call_zuuba("stop", session_id, title, cwd, payload)
        if isinstance(result, dict) and result.get("action") == "answer" and result.get("text"):
            print(json.dumps({"decision": "block", "reason": result["text"]}))


if __name__ == "__main__":
    main()
