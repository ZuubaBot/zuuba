#!/usr/bin/env python3
"""change_guard: Antigravity's PreToolUse hook for run_command.

A thin layer over two of Zuuba's guards (guards/README.md). It holds no rule
of its own: it reads the command Antigravity is about to run (camelCase JSON
on stdin: `toolCall.args.CommandLine` and `cwd`) and asks the guard when that
command merges or opens a pull request.

  gh pr merge [<pr>]   ->  zuuba review check [<pr>]   a "no" returns decision="deny"
  gh pr create         ->  zuuba review size           advisory only (allows)

Fails open: a command it cannot read, a project that is not Zuuba's, or a
guard that could not answer allows the command.
"""

import json
import os
import re
import subprocess
import sys

ZUUBA = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "..", "bin", "zuuba")
TAKES_VALUE = {"-b", "--body", "-F", "--body-file", "-t", "--subject", "-A", "--author-email", "--match-head-commit"}

HEREDOC = re.compile(r"<<-?\s*\\?['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?")
PIECE = re.compile(r"""[ \t\r]+|\n|'[^']*'|"(?:[^"\\]|\\.)*"|&&|\|\||\$\(|[;&|()`]|[^\s'";&|()`]+""")
BETWEEN = ("&&", "||", "$(", ";", "&", "|", "(", ")", "`", "\n")


def runs(command):
    kept, until = [], None
    for line in command.splitlines():
        if until is not None:
            until = None if line.strip() == until else until
            continue
        m = HEREDOC.search(line)
        if m:
            until = m.group(1)
        kept.append(line)
    commands, words, joined = [], [], False
    for piece in PIECE.findall("\n".join(kept)):
        if piece in BETWEEN:
            if words:
                commands.append(words)
            words, joined = [], False
        elif piece.isspace():
            joined = False
        else:
            text = piece[1:-1] if len(piece) > 1 and piece[0] in "'\"" and piece[-1] == piece[0] else piece
            if joined:
                words[-1] += text
            else:
                words.append(text)
            joined = True
    if words:
        commands.append(words)
    return commands


def find(command, cwd):
    for words in runs(command):
        while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]
        if words[:1] == ["cd"] and len(words) > 1:
            target = os.path.expanduser(words[1])
            target = target if os.path.isabs(target) else os.path.join(cwd, target)
            cwd = target if os.path.isdir(target) else cwd
        elif words[:2] == ["gh", "pr"] and words[2:3] in (["merge"], ["create"]):
            return words[2], words[3:], cwd
    return None


def change_named(args):
    if any(word in ("-R", "--repo") or word.startswith("--repo=") for word in args):
        return False
    skip = False
    for word in args:
        if skip:
            skip = False
        elif word in TAKES_VALUE:
            skip = True
        elif not word.startswith("-"):
            return word
    return None


def zuuba(args, cwd):
    try:
        p = subprocess.run([sys.executable, ZUUBA] + args, cwd=cwd, capture_output=True, text=True, timeout=50)
        return p.returncode, json.loads(p.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 1, None


# What the hook answers when it lets a command through. Antigravity's hooks
# page marks `decision` required; `allow` "delegates to the next hook or
# default policy", so the user's own permission rules still apply (unlike
# `auto_approve`). Read on 2026-12-07.
PASS = {"decision": "allow"}


def decide(stdin):
    try:
        event = json.load(stdin)
        tool_call = event.get("toolCall") or {}
        args_obj = tool_call.get("args") or {}
        command = args_obj.get("CommandLine") or args_obj.get("command") or ""
        cwd = event.get("cwd") or (event.get("workspacePaths") or [None])[0] or os.getcwd()
    except (ValueError, KeyError, TypeError, AttributeError):
        return PASS
    if not isinstance(command, str) or "gh" not in command or not os.path.isdir(cwd):
        return PASS
    found = find(command, cwd)
    if not found:
        return PASS
    what, args, cwd = found
    if what == "merge":
        change = change_named(args)
        if change is False:
            return PASS
        status, result = zuuba(["review", "check"] + ([change] if change else []), cwd)
        if status == 3 and result and result.get("why_not"):
            reason = (
                "Zuuba's review guard: this change may not merge yet. %s Get the review, then record its clean "
                "verdict with `zuuba review record %s`. Only the user can waive a review; that is recorded with "
                "`zuuba review record %s --waive \"<their reason>\"`."
                % (" ".join(result["why_not"]), result.get("pr", "<pr>"), result.get("pr", "<pr>")))
            return {"decision": "deny", "reason": reason}
    return PASS


def main():
    print(json.dumps(decide(sys.stdin)))


if __name__ == "__main__":
    main()
