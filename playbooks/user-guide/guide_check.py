#!/usr/bin/env python3
"""guide_check: which pages of a product's user guide a change touches, and
whether each was kept up to date.

    python3 guide_check.py --pages <folder> [--base <ref>] [--videos <file>] [--repo <dir>]

Run from inside the project's checkout (or point --repo at it). <folder> is the
profile's guide.pages, written from the top of the repository. Prints one JSON
document and exits:

    0  every page is sound, and every page the change touches was updated or excused
    3  a problem with a page, or a touched page that was neither (a refusal)
    1  it could not tell: not a git checkout, or the base is not here
    2  it was asked wrongly

What it checks (the page format is format.md, beside this file):

  * Every page (a Markdown file under the folder that starts with front
    matter) has an id, written lowercase with dashes, and a title. No two
    pages share an id.
  * Every pattern in a page's watch list matches at least one file git tracks.
    A pattern that matches nothing protects nothing.
  * With --base: the files the change touched are those committed since the
    point where it left <ref>, and those changed in the working tree. A page is
    touched when one of its watch patterns matches a touched file outside the
    guide's folder. A touched page is "updated" when the change also edits the
    page, "excused" when a commit in the change carries the line
    "Guide-Unchanged: <id> -- <reason>", and "stale" otherwise.
  * With --videos: the help videos grounded in a touched page, from the
    project's list of videos (guide.videos.list). Each entry names its page by
    the page's id, under "guide_id". The list is information: a list that
    cannot be read is reported and changes nothing, but an entry that names a
    page that does not exist is a problem.

Patterns are git's: a star stands for anything within one folder name, two
stars for any number of folders, a question mark for one character.

Standard library only; Python 3.9.
"""

import argparse
import json
import os
import re
import subprocess
import sys

ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
TRAILER = re.compile(r"(?m)^Guide-Unchanged:[ \t]*([a-z0-9-]+)[ \t]+(?:—|–|--|-)[ \t]*([^\s\-\u2013\u2014].*)$")


class CannotTell(Exception):
    """Exit 1: the answer could not be measured."""


# ---------------------------------------------------------------- patterns

def pattern_to_regex(pattern):
    """git's patterns: ** any number of folders, * within one name, ? one character."""
    out, i = "", 0
    while i < len(pattern):
        ch = pattern[i]
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif ch == "*":
            out += "[^/]*"
            i += 1
        elif ch == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(ch)
            i += 1
    return re.compile("^" + out + "$")


def matching(patterns, paths):
    regexes = [pattern_to_regex(p) for p in patterns]
    return sorted(p for p in paths if any(r.match(p) for r in regexes))


# ---------------------------------------------------------------- front matter

def _scalar(text):
    text = text.strip()
    if text in ("", "null", "~"):
        return None
    if text.startswith('"'):
        return json.loads(text)
    if text.startswith("'") and text.endswith("'") and len(text) >= 2:
        return text[1:-1].replace("''", "'")
    return text


def _inline_list(text):
    """[a, "b, c", 'd'] -> ['a', 'b, c', 'd']"""
    inner = text.strip()[1:-1]
    items, cur, quote, i = [], "", None, 0
    while i < len(inner):
        ch = inner[i]
        if quote:
            cur += ch
            if quote == '"' and ch == "\\":
                i += 1
                cur += inner[i] if i < len(inner) else ""
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            cur += ch
        elif ch == ",":
            items.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    if quote:
        raise ValueError("a quote is not closed")
    if cur.strip() or items:
        items.append(cur)
    values = [_scalar(x) for x in items]
    if any(v is None for v in values):
        raise ValueError("an item in the list is empty")
    return values


def front_matter(text):
    """The keys at the top of a page, or None when it has no front matter.
    Only what a page needs is read: plain values, inline lists and lists of
    "  - item" lines. Anything else is left alone, so a project's own keys
    never stop the check."""
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    if end < 0:
        return None
    fields, key = {}, None
    for line in text[4:end].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        top = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*):(?:\s+(.*))?$", line)
        if top:
            key, value = top.group(1), (top.group(2) or "").strip()
            if value.startswith("["):
                try:
                    fields[key] = _inline_list(value) if value.endswith("]") else ValueError("the list is not closed")
                except ValueError as err:
                    fields[key] = err
            elif value:
                try:
                    fields[key] = _scalar(value)
                except ValueError as err:
                    fields[key] = err
            else:
                fields[key] = []
            continue
        item = re.match(r"^\s+-\s+(.*)$", line)
        if item and key is not None and isinstance(fields.get(key), list):
            try:
                fields[key].append(_scalar(item.group(1)))
            except ValueError as err:
                fields[key] = err
    return fields


# ---------------------------------------------------------------- git

def git(repo, *args):
    proc = subprocess.run(["git", "-C", repo] + list(args), stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)
    return proc.returncode, proc.stdout


def repo_root(start):
    code, out = git(start, "rev-parse", "--show-toplevel")
    if code != 0:
        raise CannotTell("%s is not inside a git checkout" % start)
    return out.strip()


def tracked(repo):
    code, out = git(repo, "ls-files", "-c", "-z")
    if code != 0:
        raise CannotTell("git could not list the tracked files")
    return [p for p in out.split("\0") if p]


def leaving_point(repo, base):
    code, out = git(repo, "merge-base", base, "HEAD")
    if code != 0:
        raise CannotTell("no common point with %s in this checkout: fetch it, or name another base" % base)
    return out.strip()


def touched_files(repo, since):
    code, out = git(repo, "diff", "--name-only", "--no-renames", "-z", since, "HEAD")
    if code != 0:
        raise CannotTell("git could not list what changed since %s" % since[:9])
    files = {p for p in out.split("\0") if p}
    code, out = git(repo, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all")
    if code != 0:
        raise CannotTell("git could not read the working tree")
    for entry in out.split("\0"):
        if len(entry) > 3:
            files.add(entry[3:])
    return files


def excuses(repo, since):
    code, out = git(repo, "log", "--format=%B", "%s..HEAD" % since)
    if code != 0:
        raise CannotTell("git could not read the change's commits")
    return {m.group(1): m.group(2).strip() for m in TRAILER.finditer(out)}


# ---------------------------------------------------------------- pages

def load_pages(repo, folder, problems):
    root = os.path.join(repo, folder)
    if not os.path.isdir(root):
        raise CannotTell("the guide's folder %s is not in this checkout" % folder)
    pages, seen = [], {}
    for here, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            if not name.endswith(".md"):
                continue
            path = os.path.relpath(os.path.join(here, name), repo).replace(os.sep, "/")
            with open(os.path.join(here, name), encoding="utf-8") as fh:
                fields = front_matter(fh.read())
            if fields is None:
                continue                      # a README or an index, not a page
            bad = lambda why: problems.append("%s: %s" % (path, why))  # noqa: E731
            page_id, title, watch = fields.get("id"), fields.get("title"), fields.get("watch", [])
            if not isinstance(page_id, str) or not ID.match(page_id):
                bad("needs an id, written lowercase with dashes")
                page_id = None
            elif page_id in seen:
                bad("its id %s is also used by %s" % (page_id, seen[page_id]))
            else:
                seen[page_id] = path
            if not isinstance(title, str) or not title.strip():
                bad("needs a title")
            if isinstance(watch, Exception):
                bad("its watch list cannot be read: %s" % watch)
                watch = []
            elif watch is None:
                watch = []
            elif not isinstance(watch, list) or not all(isinstance(w, str) and w for w in watch):
                bad("watch must be a list of patterns")
                watch = []
            pages.append({"id": page_id, "path": path, "watch": watch})
    return pages


# ---------------------------------------------------------------- videos

def read_videos(path):
    """name -> entry, from JSON (an object of entries) or from the flat form
    "<name>:" followed by "  key: value" lines (other lines are ignored)."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if path.endswith(".json"):
        data = json.loads(text)
        if not isinstance(data, dict) or not all(isinstance(v, dict) for v in data.values()):
            raise ValueError("a list of videos is one object of named entries")
        return data
    videos, entry = {}, None
    for line in text.splitlines():
        top = re.match(r"^([a-z0-9][a-z0-9-]*):\s*$", line)
        if top:
            entry = videos.setdefault(top.group(1), {})
            continue
        field = re.match(r"^  ([a-z_][a-z0-9_]*):(?: (.*))?$", line)
        if field and entry is not None:
            try:
                entry[field.group(1)] = _scalar(field.group(2) or "")
            except ValueError:
                entry[field.group(1)] = None
    return videos


# ---------------------------------------------------------------- the check

def check(repo, folder, base=None, videos_path=None):
    repo = repo_root(repo)
    folder = folder.strip("/")
    problems = []
    pages = load_pages(repo, folder, problems)
    files = tracked(repo)
    for page in pages:
        for pattern in page["watch"]:
            if not matching([pattern], files):
                problems.append("%s: the watch pattern %s matches no tracked file" % (page["path"], pattern))

    videos, unread = None, None
    if videos_path:
        try:
            videos = read_videos(os.path.join(repo, videos_path))
        except (OSError, ValueError) as err:
            unread = "the list of videos %s could not be read (%s)" % (videos_path, err)
    ids = {p["id"] for p in pages if p["id"]}
    for name, entry in sorted((videos or {}).items()):
        page_id = entry.get("guide_id")
        if page_id not in (None, "") and page_id not in ids:
            problems.append("%s: the video %s names the page %s, which does not exist" % (videos_path, name, page_id))

    answer = {"pages": len(pages), "problems": problems, "base": None, "touched": [], "stale": [],
              "videos": [], "videos-unread": unread}
    if base:
        since = leaving_point(repo, base)
        changed = touched_files(repo, since)
        excused = excuses(repo, since)
        outside = sorted(p for p in changed if not p.startswith(folder + "/"))
        for page in pages:
            hits = matching(page["watch"], outside)
            if not hits:
                continue
            if page["path"] in changed:
                state, why = "updated", None
            elif page["id"] in excused:
                state, why = "excused", excused[page["id"]]
            else:
                state, why = "stale", None
            answer["touched"].append({"page": page["id"], "path": page["path"], "files": hits,
                                      "state": state, "reason": why})
        answer["base"] = since
        answer["stale"] = [t["page"] for t in answer["touched"] if t["state"] == "stale"]
        hit = {t["page"]: t["files"] for t in answer["touched"]}
        for name, entry in sorted((videos or {}).items()):
            if entry.get("guide_id") in hit:
                answer["videos"].append({"video": name, "title": entry.get("title") or name,
                                         "page": entry["guide_id"], "files": hit[entry["guide_id"]]})
    return answer


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--pages", required=True, help="the guide's folder, from the top of the repository")
    parser.add_argument("--base", help="the main branch as the code host has it, for a change's own check")
    parser.add_argument("--videos", help="the project's list of help videos")
    parser.add_argument("--repo", default=".", help="the project's checkout (default: here)")
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return 2 if stop.code else 0
    try:
        answer = check(args.repo, args.pages, args.base, args.videos)
    except CannotTell as err:
        print(json.dumps({"error": str(err)}, indent=1))
        return 1
    print(json.dumps(answer, indent=1))
    return 3 if answer["problems"] or answer["stale"] else 0


if __name__ == "__main__":
    sys.exit(main())
