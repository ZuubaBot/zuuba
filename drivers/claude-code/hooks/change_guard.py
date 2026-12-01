#!/usr/bin/env python3
"""change_guard: Claude Code's PreToolUse hook for the Bash tool.

A thin layer over two of Zuuba's guards (guards/README.md). It holds no rule
of its own: it reads the command Claude Code is about to run and, when that
command merges or opens a pull request, asks the guard.

  gh pr merge [<pr>]   ->  zuuba review check [<pr>]   a "no" denies the command
  gh pr create         ->  zuuba review size           a large change gets a note

The same merge is refused by `zuuba check-pr` and by the check on the code
host whether or not this hook is installed. This only tells the session
sooner, in words it can act on.

Fails open: a command it cannot read, a project that is not Zuuba's, a guard
that could not answer. Only the guard's own "no" (exit 3) denies anything.

Input and output are Claude Code's hook contract, read from its documentation
(see README.md beside this file): JSON on stdin with `tool_input.command` and
`cwd`; JSON on stdout with `hookSpecificOutput`.
"""

import json
import os
import re
import subprocess
import sys

ZUUBA = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "..", "bin", "zuuba")
# Flags of `gh pr merge` that take a value, so the value is not read as the change.
TAKES_VALUE = {"-b", "--body", "-F", "--body-file", "-t", "--subject", "-A", "--author-email", "--match-head-commit"}


HEREDOC = re.compile(r"<<-?\s*\\?['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?")
PIECE = re.compile(r"""[ \t\r]+|\n|'[^']*'|"(?:[^"\\]|\\.)*"|&&|\|\||\$\(|[;&|()`]|[^\s'";&|()`]+""")
BETWEEN = ("&&", "||", "$(", ";", "&", "|", "(", ")", "`", "\n")


def runs(command):
    """The commands a shell would run from this text, each a list of words.
    Heredoc bodies are dropped and quoted text stays inside its word, so a
    commit message that mentions a merge is never read as one."""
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
                words[-1] += text   # --body="some words" is one word
            else:
                words.append(text)
            joined = True
    if words:
        commands.append(words)
    return commands


def find(command, cwd):
    """(what, argument words, the folder it runs in) for the first `gh pr
    merge` or `gh pr create` the command would run, or None."""
    for words in runs(command):
        while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]   # VAR=value in front of a command
        if words[:1] == ["cd"] and len(words) > 1:
            target = os.path.expanduser(words[1])
            target = target if os.path.isabs(target) else os.path.join(cwd, target)
            cwd = target if os.path.isdir(target) else cwd
        elif words[:2] == ["gh", "pr"] and words[2:3] in (["merge"], ["create"]):
            return words[2], words[3:], cwd
    return None


def change_named(args):
    """The change `gh pr merge` was pointed at, None for the current
    branch's. False when it is in another repository: not ours to judge."""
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
    """(exit status, the JSON answer or None)."""
    try:
        p = subprocess.run([sys.executable, ZUUBA] + args, cwd=cwd, capture_output=True, text=True, timeout=50)
        return p.returncode, json.loads(p.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 1, None


def answer(**fields):
    print(json.dumps({"hookSpecificOutput": dict(fields, hookEventName="PreToolUse")}))


def main():
    try:
        event = json.load(sys.stdin)
        command = event["tool_input"]["command"]
        cwd = event.get("cwd") or os.getcwd()
    except (ValueError, KeyError, TypeError):
        return
    if "gh" not in command or not os.path.isdir(cwd):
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
            answer(permissionDecision="deny", permissionDecisionReason=(
                "Zuuba's review guard: this change may not merge yet. %s Get the review, then record its clean "
                "verdict with `zuuba review record %s`. Only the user can waive a review; that is recorded with "
                "`zuuba review record %s --waive \"<their reason>\"`."
                % (" ".join(result["why_not"]), result.get("pr", "<pr>"), result.get("pr", "<pr>"))))
        elif status == 0 and result and result.get("notes"):
            answer(additionalContext="Zuuba: " + " ".join(result["notes"]))
    else:
        status, result = zuuba(["review", "size"], cwd)
        if status == 0 and result and result.get("notes"):
            answer(additionalContext="Zuuba, on the size of this change: " + " ".join(result["notes"]))


if __name__ == "__main__":
    main()
