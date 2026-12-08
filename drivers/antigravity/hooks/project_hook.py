#!/usr/bin/env python3
"""project_hook: Antigravity PreToolUse/PostToolUse adapter for project shell hooks.

Runs a project's shell-command hooks (written for the Claude Code / Codex
snake_case hook stdin contract) inside an Antigravity session, scoped strictly
to that project's repository and its git worktrees.

Usage (wired automatically by `zuuba up` into the per-project plugin):
  project_hook.py --config /path/to/project_hooks.json

Fails open: missing config, unparseable input, a session outside the target
repository, or a hook timeout never blocks a tool call.
"""

import argparse
import json
import os
import subprocess
import sys


def _git_common_dir(path):
    try:
        p = subprocess.run(
            ["git", "-C", path, "rev-parse", "--git-common-dir"],
            capture_output=True, text=True, timeout=5,
        )
        if p.returncode == 0 and p.stdout.strip():
            return os.path.realpath(os.path.join(path, p.stdout.strip()))
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def _git_toplevel(path):
    try:
        p = subprocess.run(
            ["git", "-C", path, "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=5,
        )
        if p.returncode == 0 and p.stdout.strip():
            return os.path.realpath(p.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def _same_project(cwd, checkout):
    if not cwd or not checkout:
        return False
    real_cwd = os.path.realpath(cwd)
    real_checkout = os.path.realpath(checkout)
    if real_cwd == real_checkout or real_cwd.startswith(real_checkout + os.sep):
        return True
    cwd_common = _git_common_dir(real_cwd)
    checkout_common = _git_common_dir(real_checkout)
    return bool(cwd_common and checkout_common and cwd_common == checkout_common)


def _deny_reason(proc):
    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    if stdout:
        try:
            obj = json.loads(stdout)
        except ValueError:
            obj = None
        if isinstance(obj, dict):
            if str(obj.get("decision") or "").lower() in ("block", "deny"):
                return str(obj.get("reason") or stderr or "blocked by project hook").strip()
            hso = obj.get("hookSpecificOutput")
            if isinstance(hso, dict) and str(hso.get("permissionDecision") or "").lower() == "deny":
                return str(hso.get("permissionDecisionReason") or obj.get("reason") or stderr or "blocked by project hook").strip()
    if proc.returncode == 2:
        return stderr or stdout or "blocked by project hook"
    return None


def main():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--config", required=True)
    args, _unknown = parser.parse_known_args()

    try:
        with open(args.config, encoding="utf-8") as fh:
            cfg = json.load(fh)
        event = json.load(sys.stdin)
    except (OSError, ValueError):
        return

    if not isinstance(cfg, dict) or not isinstance(event, dict):
        return

    event_name = event.get("hookEventName") or "PreToolUse"
    checkout = cfg.get("checkout") or ""
    commands = (cfg.get("hooks") or {}).get(event_name) or []
    if not commands:
        if event_name == "PostToolUse":
            print("{}")
        return

    cwd = event.get("cwd") or (event.get("workspacePaths") or [None])[0] or ""
    if not cwd or not os.path.isdir(cwd) or not _same_project(cwd, checkout):
        if event_name == "PostToolUse":
            print("{}")
        return

    tool_call = event.get("toolCall") or {}
    tool_args = tool_call.get("args") or {}
    command = tool_args.get("CommandLine") or tool_args.get("command") or ""
    if not isinstance(command, str) or not command:
        if event_name == "PostToolUse":
            print("{}")
        return

    project_dir = _git_toplevel(cwd) or os.path.realpath(checkout)
    adapted = {
        "hook_event_name": event_name,
        "session_id": event.get("conversationId") or "",
        "cwd": cwd,
        "tool_name": "Bash",
        "tool_input": {"command": command},
    }
    if event_name == "PostToolUse":
        adapted["tool_response"] = {"error": event.get("error")} if event.get("error") else {}

    payload = json.dumps(adapted)
    env = dict(os.environ, CLAUDE_PROJECT_DIR=project_dir)

    for hook_cmd in commands:
        if not isinstance(hook_cmd, str) or not hook_cmd.strip():
            continue
        try:
            proc = subprocess.run(
                ["/bin/sh", "-c", hook_cmd],
                cwd=project_dir,
                env=env,
                input=payload,
                capture_output=True,
                text=True,
                timeout=50,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if event_name == "PreToolUse":
            reason = _deny_reason(proc)
            if reason:
                print(json.dumps({"decision": "deny", "reason": reason}))
                return

    if event_name == "PostToolUse":
        print("{}")


if __name__ == "__main__":
    main()
