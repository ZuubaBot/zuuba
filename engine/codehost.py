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


# --- before a project has a profile: what setup and the installer ask -----------

# An address of a repository on the code host, as git writes one: over the web,
# or over a secure shell in either of its two forms.
ORIGIN = re.compile(r"^(?:https?://(?:[^@/]+@)?|ssh://(?:[^@/]+@)?|[^@/]+@)github\.com[:/]+"
                    r"([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$", re.I)


def ready(folder):
    """(True, None) when the code host's tool is installed and signed in;
    otherwise (False, what to do about it)."""
    try:
        p = sh(["gh", "auth", "status"], cwd=folder, check=False)
    except OSError:
        return False, "the code host's tool (gh) is not installed: install it, then run this again"
    if p.returncode != 0:
        return False, "the code host's tool is not signed in: run gh auth login, then run this again"
    return True, None


def origin(checkout):
    """Where the checkout's origin is: {"address", "host", "repository"}.
    `host` and `repository` are None for an origin that is not on the code
    host; the whole answer is None for a checkout with no origin."""
    p = sh(["git", "-C", checkout, "remote", "get-url", "origin"], check=False)
    address = p.stdout.strip()
    if p.returncode != 0 or not address:
        return None
    m = ORIGIN.match(address)
    return {"address": address, "host": "github" if m else None,
            "repository": "%s/%s" % (m.group(1), m.group(2)) if m else None}


def about(checkout, repository):
    """What the code host says of the repository itself: {"main_branch",
    "merge_methods", "delete_branch"}, each None when the host did not say.
    `merge_methods` are the ways it lets a change merge, in the profile's
    words. Raises RuntimeError when the code host cannot answer."""
    try:
        p = sh(["gh", "api", "repos/" + repository], cwd=checkout, check=False)
    except OSError as e:
        raise RuntimeError("the code host's tool cannot be run: %s" % e)
    if p.returncode != 0:
        raise RuntimeError("the code host did not answer: %s" % (" ".join(p.stderr.split())[:300] or "no reason given"))
    try:
        info = json.loads(p.stdout)
    except ValueError:
        raise RuntimeError("the code host's answer could not be read")
    if not isinstance(info, dict):
        raise RuntimeError("the code host's answer could not be read")
    allowed = [(word, info.get(key)) for word, key in (("squash", "allow_squash_merge"), ("merge", "allow_merge_commit"),
                                                       ("rebase", "allow_rebase_merge"))]
    return {"main_branch": info.get("default_branch") or None,
            "merge_methods": None if all(v is None for _w, v in allowed) else [w for w, v in allowed if v],
            "delete_branch": info.get("delete_branch_on_merge")}
