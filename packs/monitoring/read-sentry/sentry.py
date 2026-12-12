#!/usr/bin/env python3
"""sentry.py: read production errors from Sentry. It only reads.

  sentry.py proof    --org ORG --project P... --start S --end E
  sentry.py errors   (the same, and --leave-out FILE --account-tag TAG)
  sentry.py failures --org ORG --project P... --start S --end E
  sentry.py history  --org ORG --project P... --end E --id ISSUE...

Everything about one project is an argument, taken from the profile entry's
`where`. The token is read from ZUUBA_SENTRY_TOKEN, in the environment or in
the machine's access file (--access); it is never an argument and never
printed. One JSON document comes back, in the pack's form (README.md, "What
every reader prints"). SKILL.md beside this file says what each rule guards
against.
"""

import datetime as dt
import os
import re
import sys
import urllib.parse

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import readerkit as kit  # noqa: E402

READER = "read-sentry"
TOKEN = "ZUUBA_SENTRY_TOKEN"
PAGE = 100           # the most the tool gives in one page
PAGES = 10           # and the most pages one read follows
HANG = re.compile(r"ApplicationNotResponding|\bANR\b|App Hang", re.I)
BARE = re.compile(r"^[\w.@:+-]+$")
NAME = re.compile(r"^[\w.-]+$")
FIX_TOKEN = ("Make a token of this reader's own that can read issues and events, and keep it under %s on this machine. "
             "Do not put it in place of a token something else uses." % TOKEN)
CANNOT_TELL = [
    "An error on a server that does not report to this tool: only the projects named were read.",
    "A crash on a phone is sent when the app is next opened, so it can arrive after the window that held it.",
    "For an error older than the window, when it first happened inside the window: the tool is not asked for that.",
]


def parse():
    p = kit.Parser(prog="sentry.py")
    p.add_argument("read", choices=["proof", "errors", "failures", "history"])
    p.add_argument("--org", default="")
    p.add_argument("--project", action="append", default=[])
    p.add_argument("--host", default="sentry.io")
    p.add_argument("--environment", default="")
    p.add_argument("--start", default="")
    p.add_argument("--end", default="")
    p.add_argument("--leave-out", default="", metavar="FILE")
    p.add_argument("--account-tag", default="")
    p.add_argument("--id", action="append", default=[])
    p.add_argument("--access", default="", metavar="FILE")
    p.add_argument("--max-rows", type=int, default=100)
    p.add_argument("--frames", type=int, default=30, help="how many errors to fetch the place in the code for")
    a = p.parse_args()
    if not a.org or not a.project:
        raise kit.Stop("bad-arguments", "no --org or no --project given: nowhere to read", status=2)
    for name in [a.org, a.host] + a.project + [n for n in (a.account_tag, a.environment) if n] + a.id:
        if not NAME.match(name):
            raise kit.Stop("bad-arguments", "not a name the tool accepts: %s" % name, status=2)
    return a


class Tool:
    def __init__(self, a):
        self.a, self.calls = a, 0
        self.token = kit.setting(TOKEN, a.access or None, fix=FIX_TOKEN)
        self.base = (os.environ.get("ZUUBA_SENTRY_API") or "https://" + a.host).rstrip("/") + "/api/0/organizations/%s/" % a.org

    def get(self, path, params=(), soft=()):
        """One page: (JSON, the cursor of the next page or None). A status in
        `soft` comes back as (None, the status and what the tool said)."""
        self.calls += 1
        status, heads, payload = kit.fetch(self.base + path + ("?" + urllib.parse.urlencode(list(params)) if params else ""), self.token)
        if status in soft:
            return None, "%d: %s" % (status, kit.said(payload))
        if status == 401:
            raise kit.Stop("signed-out", "the tool did not accept the token: it has run out or was withdrawn", FIX_TOKEN)
        if status == 403:
            raise kit.Stop("not-allowed", "the token is accepted but may not read this: %s" % kit.said(payload),
                           "A token made for uploading builds cannot read issues. " + FIX_TOKEN)
        if status == 404:
            raise kit.Stop("nothing-there", "the tool has no such organization, project or issue: %s" % path,
                           "Check the names in the profile entry's where, and the host for the region the data is kept in.")
        if status == 429:
            raise kit.Stop("turned-away", "the tool turned the read away for asking too often", "Read again later.")
        if status >= 400 or not isinstance(payload, (dict, list)):
            raise kit.Stop("failed", "the tool answered %d: %s" % (status, kit.said(payload)))
        nxt = re.search(r'rel="next";\s*results="true";\s*cursor="([^"]+)"', heads.get("Link") or "")
        return payload, (nxt.group(1) if nxt else None)

    def pages(self, path, params, soft=()):
        """Every page, up to PAGES. Returns (rows, whether it stopped early, why it failed or None)."""
        rows, cursor = [], None
        for _ in range(PAGES):
            payload, nxt = self.get(path, list(params) + ([("cursor", cursor)] if cursor else []), soft)
            if payload is None:
                return rows, False, nxt
            rows += payload.get("data", []) if isinstance(payload, dict) else payload
            if not nxt:
                return rows, False, None
            cursor = nxt
        return rows, True, None


def stamp(when):
    return when.strftime("%Y-%m-%dT%H:%M:%S")


def scope(a, start=None, end=None):
    params = [("project", p) for p in a.project]
    if a.environment:
        params.append(("environment", a.environment))
    if start:
        params += [("start", stamp(start)), ("end", stamp(end))]
    return params


def leaving_out(a, ids):
    """Search terms that drop the accounts given, and what to say about it.
    Each account is its own term: that form is in the tool's documentation.
    No accounts: no term at all."""
    said = {"given": len(ids), "done": False, "by": [], "why": "none given"}
    if not ids:
        return "", said
    if not a.account_tag:
        return "", dict(said, why="no tag that carries the account was named")
    if any('"' in i for i in ids):
        return "", dict(said, why="an identifier holds a quote, which cannot be written safely in a search")
    terms = " ".join("!%s:%s" % (a.account_tag, i if BARE.match(i) else '"%s"' % i) for i in ids)
    if len(terms) > 6000:
        return "", dict(said, why="too many to fit in one search")
    return terms, dict(said, done=True, by=[a.account_tag], why="")


def base(a, tool, start, end, **more):
    doc = kit.answer(READER, a.read, asked={"start": kit.iso(start), "end": kit.iso(end)},
                     covered={"start": kit.iso(start), "end": kit.iso(end)}, **more)
    doc["looked-at"] = dict({"host": a.host, "organization": a.org, "projects": a.project,
                             "environment": a.environment or "every environment"}, **doc["looked-at"])
    doc["complete-through"] = kit.iso(min(end, kit.now()))
    doc["cannot-tell"] = list(CANNOT_TELL)
    return doc


def finish(doc, tool):
    doc["cost"] = {"requests": tool.calls, "amount": None, "currency": None,
                   "note": "The tool states no charge for being read. It limits how often it is asked."}
    kit.out(doc)


def moment(text):
    try:
        return kit.instant(text, "a time from the tool")
    except kit.Stop:
        return None


# --- the reads -----------------------------------------------------------------------

def read_proof(a, tool):
    """This tool holds no ordinary events, only what went wrong. So the proof
    is two counts through the same search as the error read: events inside the
    window, and issues of any status over 14 days."""
    start, end = kit.window(a.start, a.end)
    terms, left = leaving_out(a, kit.leave_out(a.leave_out))
    rows, unread = [], []
    for project in a.project:
        one = [("project", project)] + ([("environment", a.environment)] if a.environment else [])
        counted, why = tool.get("events/", one + [("dataset", "errors"), ("field", "count()"), ("start", stamp(start)),
                                                   ("end", stamp(end)), ("query", terms), ("per_page", "1")], soft=(400, 403))
        if counted is None:
            unread.append({"what": "events inside the window, %s" % project, "why": why})
        inside = sum(int(r.get("count()") or 0) for r in (counted or {}).get("data", []))
        wider, _ = tool.get("issues/", one + [("statsPeriod", "14d"), ("query", terms), ("limit", str(PAGE))])
        rows.append({"service": project, "what": "events inside the window", "count": inside,
                     "wider": {"what": "issues of any status seen in 14 days", "count": len(wider),
                               "or-more": len(wider) >= PAGE}})
    doc = base(a, tool, start, end, rows=rows, unread=unread,
               proved=all(r["count"] > 0 or r["wider"]["count"] > 0 for r in rows))
    doc["left-out"] = left
    doc["missing"] = ["nothing at all in 14 days: %s" % r["service"] for r in rows if not r["count"] and not r["wider"]["count"]]
    doc["cannot-tell"].append("This tool keeps only what went wrong, so its proof is that the same search finds anything at all: "
                              "events in the window, or failing that issues of any status in 14 days. "
                              "A project with nothing in 14 days fails its proof and needs a person to look.")
    finish(doc, tool)


def place_of(tool, issue_id):
    """Where the tool says the newest event was raised: the innermost frame in
    the project's own code, else the innermost frame of any."""
    event, why = tool.get("issues/%s/events/latest/" % issue_id, soft=(400, 403, 404))
    if event is None:
        return None, None
    frames = [f for entry in event.get("entries") or [] if entry.get("type") == "exception"
              for value in (entry.get("data") or {}).get("values") or []
              for f in ((value.get("stacktrace") or {}).get("frames") or [])]
    if not frames:
        return None, None
    own = [f for f in frames if f.get("inApp")]
    f = (own or frames)[-1]
    return "%s:%s %s" % (f.get("filename") or f.get("absPath") or "?", f.get("lineNo") or "?", f.get("function") or ""), bool(own)


def read_errors(a, tool):
    start, end = kit.window(a.start, a.end)
    terms, left = leaving_out(a, kit.leave_out(a.leave_out))
    missing, unread = [], []
    # An empty query, not the tool's default: an error someone muted in the tool is still an error here.
    issues, capped, _ = tool.pages("issues/", scope(a, start, end) + [("query", terms), ("limit", str(PAGE)), ("sort", "date")])
    if capped:
        unread.append({"what": "every issue in the window", "why": "more than %d issues; the oldest were not read" % (PAGE * PAGES)})
    listed = len(issues)
    # The tool can list an issue whose last event is older than the window. Dropped before anything is counted.
    issues = [i for i in issues if not moment(last_seen(i)) or moment(last_seen(i)) >= start]
    if listed - len(issues):
        missing.append("%d issues were listed with no event inside the window, and dropped" % (listed - len(issues)))

    # What the list gives as counts may be for an issue's whole life. Counts inside the window are asked for apart.
    fields = ["issue", "count()", "count_unique(user)", "last_seen()"] + (["count_unique(%s)" % a.account_tag] if a.account_tag else [])
    inside, why = counts_inside(tool, a, start, end, terms, fields)
    if inside is None and a.account_tag:
        inside, why = counts_inside(tool, a, start, end, terms, fields[:-1])
        if inside is not None:
            unread.append({"what": "distinct accounts for each error", "why": "the tool refused the tag as something to count"})
    if inside is None:
        unread.append({"what": "counts inside the window", "why": why + " (counts marked -life are for an error's whole life)"})

    rows = []
    for i in issues:
        life = i.get("lifetime") or {}
        born = life.get("firstSeen") or i.get("firstSeen")
        got = (inside or {}).get(i.get("shortId")) or {}
        meta = i.get("metadata") or {}
        title = i.get("title") or meta.get("title") or "untitled"
        rows.append({
            "service": (i.get("project") or {}).get("slug"), "level": i.get("level"),
            "crash": i.get("level") == "fatal" or i.get("isUnhandled") is True or bool(HANG.search(title + " " + str(meta.get("type") or ""))),
            "by": "level", "signature": kit.signature(title), "place": i.get("culprit") or None, "own-code": None,
            "id": i.get("id"), "short-id": i.get("shortId"), "status": i.get("status"),
            "count": got.get("count()"), "accounts": got.get("count_unique(%s)" % a.account_tag) if a.account_tag else None,
            "people": got.get("count_unique(user)"),
            "first": born if moment(born) and moment(born) >= start else None,
            "last": got.get("last_seen()") or last_seen(i), "born": born, "sample": i.get("permalink"),
            "count-life": number(life.get("count") or i.get("count")), "people-life": number(life.get("userCount") or i.get("userCount")),
        })
    # The place in the code, for the errors that most need one: crashes first, then the newest-born, then the commonest.
    order = sorted(rows, key=lambda r: (not r["crash"], r["first"] is None, -(r["count"] or r["count-life"] or 0)))
    for r in order[:max(0, a.frames)]:
        place, own = place_of(tool, r["id"])
        if place:
            r["place"], r["own-code"] = place, own
    if len(order) > a.frames:
        missing.append("the place in the code was fetched for %d errors of %d; the others carry the tool's one-line guess" % (a.frames, len(order)))
    rows, dropped = kit.keep_rows(rows, a.max_rows, lambda r: r["crash"] or r["own-code"] is True)
    if dropped:
        missing.append("%d rows with the smallest counts were dropped to keep to %d; no crash and no error placed in the project's own code was dropped"
                       % (dropped, a.max_rows))
    doc = base(a, tool, start, end, rows=rows, missing=missing, unread=unread)
    doc["left-out"] = left
    finish(doc, tool)


def last_seen(issue):
    return (issue.get("lifetime") or {}).get("lastSeen") or issue.get("lastSeen")


def number(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def counts_inside(tool, a, start, end, terms, fields):
    """{short id: counts inside the window}, or (None, why)."""
    params = scope(a, start, end) + [("dataset", "errors")] + [("field", f) for f in fields] + [("query", terms), ("per_page", str(PAGE))]
    rows, capped, why = tool.pages("events/", params, soft=(400, 403))
    if why:
        return None, why
    return {r.get("issue"): r for r in rows}, None


def read_failures(a, tool):
    start, end = kit.window(a.start, a.end)
    doc = base(a, tool, start, end)
    doc["cannot-tell"].append("What the platform counted as failed: this reader reads none of it from this tool. "
                              "A scheduled job that never ran and a server that fell over are not seen here.")
    finish(doc, tool)


def read_history(a, tool):
    end = kit.instant(a.end, "end")
    if not a.id:
        raise kit.Stop("bad-arguments", "history needs --id, the tool's own id for the error (several, if one fault has several)", status=2)
    last = end.date()
    days = [last - dt.timedelta(days=n) for n in range(13, -1, -1)]
    counted = dict.fromkeys(days, 0)
    for issue_id in a.id:
        issue, _ = tool.get("issues/%s/" % issue_id)
        for at, n in (issue.get("stats") or {}).get("30d") or []:
            d = dt.datetime.fromtimestamp(at, kit.UTC).date()
            if d in counted:
                counted[d] += int(n or 0)
    doc = base(a, tool, end - dt.timedelta(days=14), end, rows=[{"day": d.isoformat(), "count": counted[d]} for d in days])
    doc["looked-at"]["issues"] = a.id
    doc["complete-through"] = min(last, kit.now().date() - dt.timedelta(days=1)).isoformat()   # today is still filling
    doc["cannot-tell"].append("Days here are days of universal time, and accounts are not left out of them: the tool counts whole issues by day.")
    doc["left-out"] = {"given": 0, "done": False, "by": [], "why": "the tool's daily counts cannot be filtered by account"}
    finish(doc, tool)


def main():
    a = parse()
    if a.read == "history":
        kit.instant(a.end, "end")
    else:
        kit.window(a.start, a.end)   # before the token is even looked for
    tool = Tool(a)
    {"proof": read_proof, "errors": read_errors, "failures": read_failures, "history": read_history}[a.read](a, tool)


if __name__ == "__main__":
    kit.run(READER, main)
