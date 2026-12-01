"""codehost: what the guards ask the code host, and the one thing they write there.

The guards need a change's state, size and reviews, and whether a branch's
work has landed. All of it is asked through the code host's command-line
tool, here and in merge.py and nowhere else in the engine.

Every function raises RuntimeError when the code host cannot answer. A guard
then says it could not measure; it never guesses.
"""

import json
import re

from base import sh

PR_FIELDS = "number,state,isDraft,baseRefName,headRefName,headRefOid,title,body,url"
# The code host lists at most this many files of one change.
FILES_CAP = 3000


def _gh(ctx, args, cwd=None):
    try:
        p = sh(["gh"] + args, cwd=cwd or ctx.checkout, check=False)
    except OSError as e:
        raise RuntimeError("the code host's tool cannot be run: %s" % e)
    if p.returncode != 0:
        raise RuntimeError("the code host did not answer (%s): %s"
                           % (" ".join(args[:3]), " ".join(p.stderr.split())[:300] or "no reason given"))
    return p.stdout


def _pages(text):
    """Every item of a listing that came back as one JSON array per page."""
    items, at, decoder = [], 0, json.JSONDecoder()
    while True:
        m = re.compile(r"\s*").match(text, at)
        at = m.end()
        if at >= len(text):
            return items
        try:
            page, at = decoder.raw_decode(text, at)
        except ValueError:
            raise RuntimeError("the code host's answer could not be read")
        items += page if isinstance(page, list) else [page]


def _listing(ctx, path):
    return _pages(_gh(ctx, ["api", "--paginate", "repos/%s/%s?per_page=100"
                            % (ctx.profile["code_home"]["repository"], path)]))


def pull(ctx, ref=None, cwd=None):
    """One change: by number, address or branch, or the one that belongs to
    the branch checked out in `cwd`."""
    try:
        info = json.loads(_gh(ctx, ["pr", "view"] + ([str(ref)] if ref else []) + ["--json", PR_FIELDS], cwd=cwd))
    except ValueError:
        raise RuntimeError("the code host's answer could not be read")
    if not isinstance(info, dict) or not info.get("number") or not info.get("headRefOid"):
        raise RuntimeError("the code host's answer names no change")
    return info


def files(ctx, number):
    """[(path, lines added, lines removed)] for every file the change touches."""
    return [(str(f.get("filename", "")), int(f.get("additions") or 0), int(f.get("deletions") or 0))
            for f in _listing(ctx, "pulls/%d/files" % number) if isinstance(f, dict)]


def reviews(ctx, number):
    """The reviews on a change, oldest first: dicts with "by", "association",
    "state", "body", "commit", "at"."""
    return [{"by": (r.get("user") or {}).get("login"), "association": r.get("author_association"),
             "state": r.get("state"), "body": r.get("body") or "", "commit": r.get("commit_id"),
             "at": r.get("submitted_at")}
            for r in _listing(ctx, "pulls/%d/reviews" % number) if isinstance(r, dict)]


def comment_review(ctx, number, commit, body):
    """Leave a review that only comments, on that exact commit."""
    _gh(ctx, ["api", "--method", "POST", "repos/%s/pulls/%d/reviews" % (ctx.profile["code_home"]["repository"], number),
              "-f", "commit_id=" + commit, "-f", "event=COMMENT", "-f", "body=" + body])


def merged_from(ctx, branch):
    """The latest merged change made from a branch of that name, or None:
    {"number", "head", "at"}."""
    try:
        rows = json.loads(_gh(ctx, ["pr", "list", "--head", branch, "--state", "merged", "--limit", "1",
                                    "--json", "number,headRefOid,mergedAt"]))
    except ValueError:
        raise RuntimeError("the code host's answer could not be read")
    if not rows:
        return None
    return {"number": rows[0].get("number"), "head": rows[0].get("headRefOid"), "at": rows[0].get("mergedAt")}


def changes_holding(ctx, commit):
    """The changes the code host ties to a commit: [{"number", "open",
    "merged_at"}]."""
    return [{"number": p.get("number"), "open": p.get("state") == "open", "merged_at": p.get("merged_at")}
            for p in _listing(ctx, "commits/%s/pulls" % commit) if isinstance(p, dict)]
