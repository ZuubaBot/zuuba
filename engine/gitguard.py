"""gitguard: the two guards git itself runs, whatever tool made the commit.

  guard commit-subject FILE   from git's commit-msg hook: a commit of any size
                              worth naming must say what it changed
  guard push REMOTE           from git's pre-push hook, with what is being
                              pushed on stdin: work that needs a reviewer of
                              its own never goes straight to the main branch

Both answer in JSON like every command, and also say a refusal in plain words
on stderr, where a person at a terminal reads it. Exit 3 is a refusal. The
hooks in guards/git-hooks/ let a commit or a push through on any other
failure: a guard that cannot measure does not block.
"""

import os
import re
import sys

import review
from base import out, sh

ZERO = re.compile(r"^0+$")
# A subject made only of these says nothing about what changed.
VAGUE = set("a and assorted bug bugfix bugfixes bugs change changed changes clean cleanup code commit edit edits few "
            "final fix fixed fixes fixing improvements issue issues latest lots many minor misc more multi multiple "
            "new of other some small stuff the things tweak tweaks up update updated updates various wip work".split())
VAGUE_OVER_LINES, VAGUE_OVER_FILES = 50, 3
# The line in a commit message that lets a large push through, with its reason.
DIRECT = re.compile(r"(?im)^direct push because:[ \t]*\S")


def refuse(ctx, answer, message):
    sys.stderr.write("zuuba: %s\n" % message)
    out(ctx.answer(dict(answer, ok=True, allowed=False, message=message)))
    raise SystemExit(review.REFUSED)


def subject_of(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.strip() and not line.startswith("#"):
                return line.strip()
    return ""


def vague(subject):
    """Does every word of it say nothing? A subject git writes itself (a
    merge, a revert, a fixup) always names what it acts on, so it never is."""
    words = re.findall(r"[a-z0-9]+", subject.lower())
    return all(w in VAGUE for w in words)


def commit_subject(ctx, args):
    subject = subject_of(args.target)
    answer = {"subject": subject}
    if not vague(subject):
        out(ctx.answer(dict(answer, ok=True, allowed=True)))
        return
    # What is staged, read through the index git is committing from: with
    # `commit -a` or named paths that is not the tree's usual index.
    index = args.git_pins.get("GIT_INDEX_FILE")
    rows = review.numstat(os.getcwd(), ["--cached"], env=dict(os.environ, GIT_INDEX_FILE=index) if index else None)
    lines, files = sum(a + r for _p, a, r in rows), len(rows)
    limits = ctx.profile["code_home"].get("commits") or {}
    over_lines = limits.get("vague_subject_lines", VAGUE_OVER_LINES)
    over_files = limits.get("vague_subject_files", VAGUE_OVER_FILES)
    answer.update(lines=lines, files=files)
    if lines <= over_lines and files <= over_files:
        out(ctx.answer(dict(answer, ok=True, allowed=True)))
        return
    refuse(ctx, answer, "the subject \"%s\" does not say what this commit changes (%d lines in %d files). Write a "
                        "subject that names the change. If it is several changes, commit them one at a time."
                        % (subject, lines, files))


def push(ctx, args):
    """Refuse a push straight to the main branch of work that would need a
    reviewer of its own as a change."""
    main_ref = "refs/heads/" + ctx.main
    notes = []
    for line in sys.stdin.read().splitlines():
        parts = line.split()
        if len(parts) != 4 or parts[2] != main_ref or ZERO.match(parts[1]):
            continue   # another branch, or a branch being deleted
        local, remote = parts[1], parts[3]
        if ZERO.match(remote):
            # The main branch is new on that remote: there is nothing to measure against.
            continue
        tree = os.getcwd()
        size = review.measure(ctx, review.numstat(tree, ["%s..%s" % (remote, local)]))
        why = review.triggers(ctx, size)
        messages = sh(["git", "-C", tree, "log", "--format=%B", "%s..%s" % (remote, local)], check=False).stdout
        answer = {"branch": ctx.main, "lines": size["lines"], "files": size["files"], "why": why}
        if why and not DIRECT.search(messages):
            refuse(ctx, answer,
                   "this push puts work straight onto %s that needs a reviewer of its own (%s). Put it on a branch "
                   "and open a change instead. If the user said to push it as it is, say so in a commit message "
                   "with a line \"Direct push because: ...\"." % (ctx.main, "; ".join(why)))
        if why:
            notes.append("pushed past the review size on the reason given in a commit message")
        new = sh(["git", "-C", tree, "log", "-1", "--format=%s", local], check=False).stdout.strip()
        old = sh(["git", "-C", tree, "log", "-1", "--format=%s", remote], check=False).stdout.strip()
        if new and new == old:
            note = "the commit being pushed has the same subject as the one before it (\"%s\"): if it is a redo, " \
                   "squash it or name it" % new
            sys.stderr.write("zuuba: %s\n" % note)
            notes.append(note)
    out(ctx.answer({"ok": True, "allowed": True, "notes": notes}))


def cmd_guard(ctx, args):
    (commit_subject if args.action == "commit-subject" else push)(ctx, args)
