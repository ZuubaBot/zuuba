#!/usr/bin/env python3
"""answer_hook: Claude Code PreToolUse (AskUserQuestion) and Stop hook for Zuuba delegation.

A thin wrapper over `zuuba answer`. It holds no rules of its own:
- On `PreToolUse` for `AskUserQuestion`, forwards the structured questions to
  `zuuba answer --provider claude-code --event dialog`. When Zuuba returns an
  answer, denies the tool call with the answer in `permissionDecisionReason`
  so the session proceeds without interrupting the user.
- On `Stop` (when `stop_hook_active` is false), forwards the last assistant
  message to `zuuba answer --provider claude-code --event stop`. When Zuuba
  returns an answer, returns `{"decision": "block", "reason": "..."}`.

Fails open on any error, non-Zuuba checkout, inactive delegation, or recursion
(`ZUUBA_IN_EVAL=1`).
"""

import json
import os
import re
import subprocess
import sys

ZUUBA = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "..", "bin", "zuuba")


def _extract_message_text(content):
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "\n".join(parts).strip()
    return ""


def _read_transcript_tail(transcript_path):
    """Return (last_assistant_text, custom_title) from a Claude Code JSONL transcript."""
    if not isinstance(transcript_path, str) or not os.path.isfile(transcript_path):
        return "", ""
    try:
        with open(transcript_path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 262_144))
            lines = fh.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return "", ""
    last_text = ""
    title = ""
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        if row.get("type") == "custom-title" and isinstance(row.get("customTitle"), str):
            title = row["customTitle"].strip()[:120]
        msg = row.get("message")
        if row.get("type") == "assistant" and isinstance(msg, dict):
            text = _extract_message_text(msg.get("content"))
            if text:
                last_text = text
    return last_text, title


_COMMAND_RE = re.compile(r"<command-name>\s*(/?[^<\s]+)\s*</command-name>(?:\s*<command-args>(.*?)</command-args>)?", re.S)
# The editor's attachments and a paste around what the person typed: neither is their words. A paste closes
# with its id repeated (`</pasted_content id="...">`).
_IDE_CONTEXT_RE = re.compile(r"<(ide_[a-z_]+|pasted_content)\b[^>]*>.*?</\1\b[^>]*>", re.S)
# What Zuuba itself told the session (the replies in engine/delegate.py): never the person's words.
ZUUBA_REPLIES = ("Zuuba, for the owner:", "Zuuba, answering for the owner:")


def _owner_words(row):
    """What the person typed in one transcript row, or "".

    A slash command counts as `/name args` only when the row is the command itself. Never tool output, a
    background task's report, a summary the tool wrote when it compacted, or Zuuba's own reply."""
    if not isinstance(row, dict) or row.get("type") != "user":
        return ""
    if row.get("isMeta") or row.get("isCompactSummary") or row.get("isVisibleInTranscriptOnly"):
        return ""
    # A typed row says a human sent it. Scheduled wake-ups (whose prompt the model wrote), background task
    # reports, rows the tool itself recorded and turns sent through the SDK carry another origin.
    origin = row.get("origin")
    if origin is not None and not (isinstance(origin, dict) and origin.get("kind") == "human"):
        return ""
    if row.get("turnOrigin") not in (None, "human") or row.get("wakeupSource") or row.get("scheduledTaskId"):
        return ""
    if origin is None and row.get("rowSource") is not None:
        return ""
    if row.get("sessionKind") == "bg":   # a background session's prompts come from whoever started it, often a model
        return ""
    msg = row.get("message")
    text = (_extract_message_text(msg.get("content")) if isinstance(msg, dict) else "").strip()
    text = _IDE_CONTEXT_RE.sub("", text).strip()   # what the editor attached, and a paste, around the person's words
    if text.startswith("[Request interrupted"):
        return ""
    if text.startswith(("<command-message>", "<command-name>")):
        command = _COMMAND_RE.search(text)
        if command:
            name = command.group(1) if command.group(1).startswith("/") else "/" + command.group(1)
            return (name + " " + (command.group(2) or "").strip()).strip()
        return ""
    return "" if text.startswith("<") or text.startswith(ZUUBA_REPLIES) else text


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
    """The first thing the person asked the session, so the decision knows the task."""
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


def _call_zuuba(event_kind, session_id, title, cwd, payload):
    cmd = [
        sys.executable, ZUUBA, "answer",
        "--provider", "claude-code",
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

    session_id = str(event.get("session_id") or "")
    transcript_path = event.get("transcript_path") or ""

    if event_name == "PreToolUse":
        if event.get("tool_name") != "AskUserQuestion":
            return
        tool_input = event.get("tool_input") or {}
        if not isinstance(tool_input, dict):
            return
        questions = tool_input.get("questions")
        payload = {"questions": questions} if isinstance(questions, list) and questions else {
            "text": json.dumps(tool_input, ensure_ascii=False)
        }
        task = _read_task(transcript_path)
        if task:
            payload["task"] = task
        latest = _read_latest(transcript_path)
        if latest and latest != task:
            payload["latest"] = latest
        _text, title = _read_transcript_tail(transcript_path)
        title = str(event.get("session_name") or title or "")
        result = _call_zuuba("dialog", session_id, title, cwd, payload)
        if isinstance(result, dict) and result.get("action") == "answer" and result.get("text"):
            reason = result["text"] + " Proceed using this answer without asking the user again."
            print(json.dumps({
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason,
                }
            }))
        return

    if event_name == "Stop":
        if event.get("stop_hook_active"):
            return
        text = event.get("last_assistant_message")
        transcript_text, title = _read_transcript_tail(transcript_path)
        if not isinstance(text, str) or not text.strip():
            text = transcript_text
        if not text or not text.strip():
            return
        title = str(event.get("session_name") or title or "")
        payload = {"text": text.strip()}
        task = _read_task(transcript_path)
        if task:
            payload["task"] = task
        latest = _read_latest(transcript_path)
        if latest and latest != task:
            payload["latest"] = latest
        result = _call_zuuba("stop", session_id, title, cwd, payload)
        if isinstance(result, dict) and result.get("action") == "answer" and result.get("text"):
            print(json.dumps({"decision": "block", "reason": result["text"]}))


if __name__ == "__main__":
    main()
