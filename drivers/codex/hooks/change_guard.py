#!/usr/bin/env python3
"""change_guard: Codex's PreToolUse hook for shell commands.

A thin layer over two of Zuuba's guards (guards/README.md). It holds no rule
of its own: it reads the command Codex is about to run and, when that command
merges or opens a pull request, asks the guard.

  gh pr merge [<pr>]   ->  zuuba review check [<pr>]   a "no" blocks (exit 2)
  gh pr create         ->  zuuba review size           a large change gets a note

Fails open: a command it cannot read, a project that is not Zuuba's, or a
guard that could not answer exits 0. Only the guard's own "no" (exit 3)
blocks the command (exit 2 with the reason on stderr).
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


def extract_command(event):
    tool_input = event.get("tool_input")
    if isinstance(tool_input, dict):
        cmd = tool_input.get("command") or tool_input.get("cmd")
        if isinstance(cmd, str):
            return cmd
    cmd = event.get("command")
    return cmd if isinstance(cmd, str) else None


def main():
    try:
        event = json.load(sys.stdin)
        command = extract_command(event)
        cwd = event.get("cwd") or os.getcwd()
    except (ValueError, KeyError, TypeError):
        return
    if not command or "gh" not in command or not os.path.isdir(cwd):
        return
    found = find(command, cwd)
    if not found:
        return
    what, args, cwd = found
    if what == "merge":
        change = change_named(args)
        if change is False:
            return
        status, result = zuuba(["review", "check"] + ([change] if change else []), cwd)
        if status == 3 and result and result.get("why_not"):
            reason = (
                "Zuuba's review guard: this change may not merge yet. %s Get the review, then record its clean "
                "verdict with `zuuba review record %s`. Only the user can waive a review; that is recorded with "
                "`zuuba review record %s --waive \"<their reason>\"`."
                % (" ".join(result["why_not"]), result.get("pr", "<pr>"), result.get("pr", "<pr>")))
            sys.stderr.write(reason + "\n")
            sys.exit(2)
        elif status == 0 and result and result.get("notes"):
            print(json.dumps({"systemMessage": "Zuuba: " + " ".join(result["notes"])}))
    else:
        status, result = zuuba(["review", "size"], cwd)
        if status == 0 and result and result.get("notes"):
            print(json.dumps({"systemMessage": "Zuuba, on the size of this change: " + " ".join(result["notes"])}))


if __name__ == "__main__":
    main()
