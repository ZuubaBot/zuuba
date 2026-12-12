"""review: does a change need a reviewer of its own, and may it merge?

A change is measured in lines of code added and removed, and in code files,
leaving out what the profile lists as not code. It needs a reviewer of its own
when it is past either size or touches a risk path (code_home.review).

A clean verdict is recorded on the change itself, on the code host, as a
review that names the head commit it was given for. Every machine and every
check that runs on the code host therefore reads the same record, and a
commit pushed after the verdict leaves the change without one.

  size [--pr PR] [--base REF]   measure this branch's change, or a change on the code host
  needs PR                      does it need a reviewer of its own, and why
  record PR [--head SHA]        record a clean verdict for the change as it stands
  check PR                      may it merge: exits 3 when it may not

`check` answers only what it measured. When the code host cannot be asked it
answers nothing (exit 1); whoever called it decides what that means.
"""

import os
import re

import codehost
from base import fail, out, sh

REFUSED = 3   # the exit status of a guard that refused
# A recorded verdict: one line of a review's body, naming the commit.
VERDICT = re.compile(r"(?m)^Zuuba review: (clean verdict|waived on the user's word) for ([0-9a-f]{40})\b")
# Whose reviews count: people the repository's owner let in.
TRUSTED = ("OWNER", "MEMBER", "COLLABORATOR")
# What a change past the largest size must say in its description.
ONE_CHANGE = re.compile(r"(?im)^\W*(one change because|split plan):[ \t*_]*\w")


def pattern_re(pattern):
    """A profile pattern as a whole-path match: a star stays inside one folder
    name, two stars cross folders, a trailing slash means everything under."""
    if pattern.endswith("/"):
        pattern += "**"
    expr, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            expr, i = expr + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            expr, i = expr + ".*", i + 2
        elif pattern[i] == "*":
            expr, i = expr + "[^/]*", i + 1
        elif pattern[i] == "?":
            expr, i = expr + "[^/]", i + 1
        else:
            expr, i = expr + re.escape(pattern[i]), i + 1
    return re.compile(expr + r"\Z")


def first_match(path, patterns):
    return next((p for p in patterns if pattern_re(p).match(path)), None)


def measure(ctx, rows):
    """The size of a change from [(path, added, removed)]: lines of code,
    code files, and the risk paths it touches. A file the profile lists as
    not code counts for nothing, risk included."""
    rules = ctx.profile["code_home"]["review"]
    code = [(path, added + removed) for path, added, removed in rows if not first_match(path, rules["not_code"])]
    risk = []
    for path, _lines in code:
        pattern = first_match(path, rules["risk_paths"])
        if pattern:
            risk.append({"path": path, "pattern": pattern})
    return {"lines": sum(n for _path, n in code), "files": len(code), "left_out": len(rows) - len(code), "risk": risk}


def triggers(ctx, size):
    """Why this change needs a reviewer of its own; empty when it does not."""
    rules = ctx.profile["code_home"]["review"]
    why = []
    if size["lines"] > rules["own_reviewer_over_lines"]:
        why.append("%d lines of code, more than %d" % (size["lines"], rules["own_reviewer_over_lines"]))
    if size["files"] >= rules["own_reviewer_from_files"]:
        why.append("%d code files, and %d or more get a reviewer" % (size["files"], rules["own_reviewer_from_files"]))
    for hit in size["risk"][:5]:
        why.append("touches %s, a risk path (%s)" % (hit["path"], hit["pattern"]))
    if len(size["risk"]) > 5:
        why.append("and %d more files on risk paths" % (len(size["risk"]) - 5))
    return why


def ceiling(ctx, size, description):
    """(note, refusal) for the size of one change. The large size is what a
    change is planned at: past it, a built change is still one change up to
    the largest, never split once built. Past the largest it must say why it
    is one."""
    rules = ctx.profile["code_home"]["review"]
    lines = size["lines"]
    if lines <= rules["large_change_lines"]:
        return None, None
    if lines <= rules["largest_change_lines"]:
        note = ("%d lines of code is a large change (more than %d): it still lands as one change up to %d. "
                "Plan the next one smaller" % (lines, rules["large_change_lines"], rules["largest_change_lines"]))
    else:
        note = ("%d lines of code is a large change (more than %d) and past %d: it lands as one change with a "
                "\"One change because: ...\" line in its description; never split finished work"
                % (lines, rules["large_change_lines"], rules["largest_change_lines"]))
    if lines <= rules["largest_change_lines"] or (description is not None and ONE_CHANGE.search(description)):
        return note, None
    return note, ("%d lines of code is past the largest one change may be (%d), and its description does not say "
                  "why. Split it, or add a line to the description: \"One change because: ...\" or "
                  "\"Split plan: ...\"" % (lines, rules["largest_change_lines"]))


def numstat(tree, args, env=None):
    """[(path, added, removed)] from git, renames followed."""
    p = sh(["git", "-C", tree, "diff", "--numstat", "-M", "-z"] + args, check=False, env=env)
    if p.returncode != 0:
        raise RuntimeError("git could not measure %s: %s" % (" ".join(args), " ".join(p.stderr.split())[:200]))
    rows, parts, i = [], p.stdout.split("\0"), 0
    while i < len(parts) and parts[i]:
        added, removed, path = (parts[i].split("\t", 2) + ["", ""])[:3]
        if path == "":   # a rename: the old and the new path follow
            path, i = parts[i + 2], i + 2
        # A file git cannot count line by line shows a dash.
        rows.append((path, int(added) if added.isdigit() else 0, int(removed) if removed.isdigit() else 0))
        i += 1
    return rows


def toplevel(path):
    p = sh(["git", "-C", path, "rev-parse", "--show-toplevel"], check=False)
    return os.path.realpath(p.stdout.strip()) if p.returncode == 0 and p.stdout.strip() else None


def local_size(ctx, tree, base=None):
    """What this branch has committed that `base` does not have."""
    base = base or "origin/" + ctx.main
    if sh(["git", "-C", tree, "rev-parse", "--verify", "-q", base + "^{commit}"], check=False).returncode != 0:
        raise RuntimeError("there is no %s here to measure against" % base)
    return dict(measure(ctx, numstat(tree, [base + "...HEAD"])), against=base)


def hosted_size(ctx, number):
    rows = codehost.files(ctx, number)
    size = measure(ctx, rows)
    if len(rows) >= codehost.FILES_CAP:
        # Past what the code host lists, the true size is larger still.
        size["listing_cut_short"] = True
    return size


def verdicts(reviews, head):
    """(the verdict in force for `head`, the latest verdict for another
    commit). A verdict is a trusted reviewer's approval on that commit, or a
    recorded line naming it. A trusted reviewer who asks for changes on the
    head commit afterwards takes the verdict away again."""
    current, other = None, None
    for r in reviews:
        if r["association"] not in TRUSTED:
            continue
        if r["state"] == "CHANGES_REQUESTED" and r["commit"] == head:
            current = {"kind": "changes asked for", "commit": head, "by": r["by"], "at": r["at"]}
            continue
        found = None
        m = VERDICT.search(r["body"])
        if m and (r["commit"] in (None, m.group(2))):
            found = {"kind": "waived" if m.group(1).startswith("waived") else "clean", "commit": m.group(2)}
        elif r["state"] == "APPROVED" and r["commit"]:
            found = {"kind": "approved", "commit": r["commit"]}
        if found:
            found.update(by=r["by"], at=r["at"])
            if found["commit"] == head:
                current = found
            else:
                other = found
    return current, other


def assess(ctx, ref, cwd=None):
    """Everything `needs` and `check` say about one change."""
    info = codehost.pull(ctx, ref, cwd)
    number, head = info["number"], info["headRefOid"]
    size = hosted_size(ctx, number)
    why = triggers(ctx, size)
    if size.get("listing_cut_short") and not why:
        why.append("too many files for the code host to list")
    answer = {"ok": True, "pr": number, "head": head, "state": info.get("state"), "lines": size["lines"],
              "files": size["files"], "left_out": size["left_out"], "needs_reviewer": bool(why), "why": why}
    return info, size, answer


def may_merge(ctx, ref, cwd=None):
    """The whole answer of `check`, with "may_merge" and "why_not"."""
    info, size, answer = assess(ctx, ref, cwd)
    why_not, notes = [], []
    if info.get("state") != "OPEN":
        why_not.append("the change is %s" % info.get("state"))
    if info.get("isDraft"):
        why_not.append("the change is still a draft")
    verdict = None
    if answer["needs_reviewer"]:
        verdict, other = verdicts(codehost.reviews(ctx, info["number"]), answer["head"])
        if verdict and verdict["kind"] == "changes asked for":
            why_not.append("it needs a reviewer of its own (%s) and %s asked for changes on its head %s"
                           % ("; ".join(answer["why"]), verdict["by"], answer["head"][:9]))
            verdict = None
        elif not verdict:
            stale = (" The verdict on record is for %s; the change has new commits since, and a fix is new code."
                     % other["commit"][:9]) if other else ""
            why_not.append("it needs a reviewer of its own (%s) and no clean verdict is recorded for its head %s.%s"
                           % ("; ".join(answer["why"]), answer["head"][:9], stale))
        elif verdict["kind"] == "waived":
            notes.append("the review was waived on the user's word")
    note, refusal = ceiling(ctx, size, info.get("body") or "")
    if note:
        notes.append(note)
    if refusal:
        why_not.append(refusal)
    answer.update(may_merge=not why_not, why_not=why_not, reviewed=bool(verdict), verdict=verdict, notes=notes)
    return answer


def record(ctx, args):
    info = codehost.pull(ctx, args.pr, os.getcwd())
    number, head = info["number"], info["headRefOid"]
    if info.get("state") != "OPEN":
        return {"ok": False, "recorded": False, "pr": number, "error": "the change is %s" % info.get("state")}
    if args.head and not (len(args.head) >= 7 and head.startswith(args.head.lower())):
        return {"ok": False, "recorded": False, "pr": number, "head": head,
                "error": "the change moved: its head is now %s, not the %s that was reviewed. Review the new "
                         "commits, then record the verdict for the head they leave." % (head[:9], args.head[:9])}
    kind = "waived" if args.waive else "clean"
    current, _other = verdicts(codehost.reviews(ctx, number), head)
    if current and current["kind"] == "changes asked for":
        if not args.waive:
            # A person's objection is not answered by recording over it.
            return {"ok": False, "recorded": False, "pr": number, "head": head,
                    "error": "%s asked for changes on this commit. Push the fix and have it reviewed; the verdict "
                             "is then recorded for the new head." % current["by"]}
    elif current and (current["kind"] == kind or kind == "waived"):
        return {"ok": True, "recorded": False, "already": True, "pr": number, "head": head, "verdict": current}
    lines = ["Zuuba review: %s for %s." % ("waived on the user's word" if args.waive else "clean verdict", head)]
    if args.waive:
        lines.append("Why: %s" % args.waive.strip())
    if args.by:
        lines.append("Reviewed by: %s" % args.by.strip())
    lines.append("A commit pushed after this one needs a verdict of its own.")
    codehost.comment_review(ctx, number, head, "\n".join(lines))
    return {"ok": True, "recorded": True, "already": False, "pr": number, "head": head, "kind": kind}


def cmd_review(ctx, args):
    if args.action == "size":
        ref = args.pr_option or args.pr
        if ref:
            info = codehost.pull(ctx, ref, os.getcwd())
            size = dict(hosted_size(ctx, info["number"]), pr=info["number"], head=info["headRefOid"])
            description = info.get("body") or ""
        else:
            tree = toplevel(os.getcwd())
            if not tree:
                fail("run this inside the project's checkout or one of its worktrees, or name a change with --pr", 2)
            size, description = local_size(ctx, tree, args.base), None
        why = triggers(ctx, size)
        note, refusal = ceiling(ctx, size, description)
        out(ctx.answer(dict(size, ok=True, needs_reviewer=bool(why), why=why, large=bool(note),
                            notes=[n for n in (note, refusal) if n])))
        return
    if args.pr_option or args.base:
        fail("--pr and --base go with size", 2)
    if args.action in ("needs", "record") and not args.pr:
        fail("name the change: review %s <pr>" % args.action, 2)
    if (args.head or args.by or args.waive) and args.action != "record":
        fail("--head, --by and --waive go with record", 2)
    if args.action == "needs":
        out(ctx.answer(assess(ctx, args.pr, os.getcwd())[2]))
    elif args.action == "record":
        answer = record(ctx, args)
        out(ctx.answer(answer))
        if not answer["ok"]:
            raise SystemExit(REFUSED)
    else:
        answer = may_merge(ctx, args.pr, os.getcwd())
        out(ctx.answer(answer))
        if not answer["may_merge"]:
            raise SystemExit(REFUSED)
