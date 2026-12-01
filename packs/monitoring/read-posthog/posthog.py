#!/usr/bin/env python3
"""posthog.py: read product usage from PostHog. It only reads.

  posthog.py reach --project ID --first DAY --last DAY --act EVENT...     one part of the product
  posthog.py acts  --project ID --first DAY --last DAY --act EVENT...     each act on its own
  posthog.py flow  --project ID --first DAY --last DAY --step EVENT... --within-days N
  posthog.py seen  --project ID --first DAY --last DAY [--act EVENT...]   first and last day seen

  --account SPEC   what names the account on an event: event:NAME, person:NAME or group:N
  --kind SPEC      what names the kind of user, in the same form
  --only SPEC=VALUE   count only events where this holds (production only, for one)
  --leave-out FILE    the accounts that are not customers, one to a line

Everything about one project is an argument, taken from the profile entry's
`where`. The key is read from ZUUBA_POSTHOG_KEY, in the environment or in the
machine's access file (--access); it is never an argument and never printed.
One JSON document comes back, in the pack's form (README.md, "What every
reader prints"). Every count is worked out by the tool; this script only adds
up what cannot be asked for in one go. SKILL.md beside this file says what each
rule guards against.
"""

import datetime as dt
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import readerkit as kit  # noqa: E402

READER = "read-posthog"
KEY = "ZUUBA_POSTHOG_KEY"
ROWS = 10000     # asked for outright: with no limit written, the tool gives 100 rows and says nothing
SAFE = re.compile(r"^[\w$ ./-]+$")
PLAIN = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")
FIX_KEY = ("Make a personal key of this reader's own that can only read queries, and keep it under %s on this machine. "
           "The key that sends events cannot read. Never keep a key in a file of the repository or in an AI tool's notes." % KEY)
CANNOT_TELL = [
    "A visitor who never signed in has no kind of user and is counted as unknown: no field on an event is documented that tells them apart.",
    "Days are days of the time zone set in the tool's own project. If that is not the profile's time zone, say so beside the figures.",
    "A phone that was offline sends its events later, dated when they happened, so the newest days can still grow.",
    "The kind of user is the one the tool held when the event arrived, on a project set up the usual way.",
    "Nothing counted may mean nothing measured: an act with no events in the period may simply send none.",
]


def parse():
    p = kit.Parser(prog="posthog.py")
    p.add_argument("read", choices=["reach", "acts", "flow", "seen"])
    p.add_argument("--project", default="")
    p.add_argument("--host", default="us.posthog.com")
    p.add_argument("--first", default="")
    p.add_argument("--last", default="")
    p.add_argument("--act", action="append", default=[])
    p.add_argument("--step", action="append", default=[])
    p.add_argument("--within-days", type=int, default=0)
    p.add_argument("--account", default="")
    p.add_argument("--kind", default="")
    p.add_argument("--only", action="append", default=[], metavar="SPEC=VALUE")
    p.add_argument("--leave-out", default="", metavar="FILE")
    p.add_argument("--timezone", default="UTC")
    p.add_argument("--access", default="", metavar="FILE")
    a = p.parse_args()
    if not re.match(r"^\d+$", a.project):
        raise kit.Stop("bad-arguments", "--project must be the project's number in the tool", status=2)
    if not re.match(r"^[\w.-]+$", a.host):
        raise kit.Stop("bad-arguments", "not a host name: %s" % a.host, status=2)
    return a


def column(spec):
    """What the tool calls a property of an event, of the person behind it, or
    one of its groups. A name is checked, never pasted in as it came."""
    where, _, name = spec.partition(":")
    if where == "group" and name in ("0", "1", "2", "3", "4"):
        return "$group_" + name
    if where not in ("event", "person") or not SAFE.match(name):
        raise kit.Stop("bad-arguments", "write a property as event:NAME, person:NAME or group:N, not %s" % spec, status=2)
    root = "properties" if where == "event" else "person.properties"
    return "%s.%s" % (root, name) if PLAIN.match(name) else "%s['%s']" % (root, name)


class Tool:
    def __init__(self, a):
        self.a, self.calls, self.capped = a, 0, False
        self.key = kit.setting(KEY, a.access or None, fix=FIX_KEY)
        self.url = (os.environ.get("ZUUBA_POSTHOG_API") or "https://" + a.host).rstrip("/") + "/api/projects/%s/query/" % a.project

    def ask(self, sql, values):
        """Rows as dicts. Every value from outside goes in beside the query,
        never inside its text."""
        self.calls += 1
        values = {name: v for name, v in values.items() if "{%s}" % name in sql}   # only what this query names
        body = {"query": {"kind": "HogQLQuery", "query": " ".join(sql.split()), "values": values},
                "refresh": "force_blocking", "name": "zuuba %s" % self.a.read}
        status, heads, payload = kit.fetch(self.url, self.key, body)
        if status == 401:
            raise kit.Stop("signed-out", "the tool did not accept the key: it was withdrawn, or it is not a personal key", FIX_KEY)
        if status == 403:
            raise kit.Stop("not-allowed", "the key is accepted but may not read this: %s" % kit.said(payload), FIX_KEY)
        if status == 404:
            raise kit.Stop("nothing-there", "the tool has no project %s on %s" % (self.a.project, self.a.host),
                           "Check the project's number and the host for the region its data is kept in.")
        if status == 429:
            raise kit.Stop("turned-away", "the tool turned the read away: its allowance for this hour is used up", "Read again later.")
        if status >= 400 or not isinstance(payload, dict) or "results" not in payload:
            raise kit.Stop("failed", "the tool answered %d: %s" % (status, kit.said(payload)))
        self.capped = self.capped or bool(payload.get("hasMore"))
        names = payload.get("columns") or []
        return [dict(zip(names, row)) for row in payload["results"]]


class Asked:
    """The conditions every query of one read shares, and their values."""

    def __init__(self, a):
        self.a, self.values = a, {}
        self.first, self.last = kit.day(a.first, "first day"), kit.day(a.last, "last day")
        self.account = column(a.account) if a.account else None
        self.kind = column(a.kind) if a.kind else None
        self.ids = kit.leave_out(a.leave_out)
        self.where = ["timestamp >= toDateTime(%s)" % self.value("%s 00:00:00" % self.first),
                      "timestamp < toDateTime(%s)" % self.value("%s 00:00:00" % (self.last + dt.timedelta(days=1)))]
        for only in a.only:
            spec, eq, wanted = only.partition("=")
            if not eq:
                raise kit.Stop("bad-arguments", "write --only as SPEC=VALUE, not %s" % only, status=2)
            self.where.append("toString(%s) = %s" % (column(spec), self.value(wanted)))
        self.kept = list(self.where)
        self.left = {"given": len(self.ids), "done": False, "by": [], "why": "none given"}
        if self.ids and not self.account:
            self.left["why"] = "nothing that names the account on an event was given"
        elif self.ids:
            self.listed = ", ".join(self.value(i) for i in self.ids)
            # An event that names no account is kept: it cannot be pinned on anyone.
            self.kept.append("coalesce(toString(%s), '') not in (%s)" % (self.account, self.listed))
            self.left.update(done=True, by=[a.account], why="")

    def value(self, v):
        name = "v%d" % len(self.values)
        self.values[name] = v
        return "{%s}" % name

    def events(self, names):
        return "event in (%s)" % ", ".join(self.value(n) for n in names)


def base(a, q, **more):
    try:
        import zoneinfo
        today = kit.now().astimezone(zoneinfo.ZoneInfo(a.timezone)).date()
    except Exception:
        raise kit.Stop("bad-arguments", "not a time zone: %s" % a.timezone, status=2)
    doc = kit.answer(READER, a.read, asked={"first": q.first.isoformat(), "last": q.last.isoformat()},
                     covered={"first": q.first.isoformat(), "last": min(q.last, today).isoformat()}, **more)
    doc["looked-at"] = {"host": a.host, "project": a.project, "only": a.only, "account": a.account or None, "kind": a.kind or None}
    # A day that is not over is not complete, and neither is a day that has not come.
    doc["complete-through"] = min(q.last, today - dt.timedelta(days=1)).isoformat()
    doc["cannot-tell"] = list(CANNOT_TELL)
    doc["left-out"] = q.left
    return doc


def finish(doc, tool, q):
    if q.left["done"]:
        # Say how many accounts that was: a figure with ten accounts cut means something else than one with none.
        seen = tool.ask("select uniqExact(toString(%s)) as accounts, uniqExact(person_id) as people, count() as times from events where %s "
                        "and toString(%s) in (%s) limit 1" % (q.account, " and ".join(q.where), q.account, q.listed), q.values)[0]
        doc["left-out"].update(accounts=seen["accounts"], people=seen["people"], times=seen["times"])
    if tool.capped:
        doc["unread"].append({"what": "every row", "why": "the tool had more rows than one read returns; the smallest are missing"})
    doc["cost"] = {"requests": tool.calls, "amount": None, "currency": None,
                   "note": "No charge is stated for a query today. The tool allows a set number each hour, and a set amount of reading."}
    kit.out(doc)


def counts(q, also=""):
    return ("uniqExact(person_id) as people, " + ("uniqExact(toString(%s)) as accounts, " % q.account if q.account else "")
            + "count() as times, toDate(min(timestamp)) as first, toDate(max(timestamp)) as last" + also)


def tidy(r, *names):
    row = {"people": r.get("people") or 0, "accounts": r.get("accounts"), "times": r.get("times") or 0}
    row.update({n: r.get(n) for n in names})
    return row


# --- the reads -----------------------------------------------------------------------

def read_acts(a, tool, together):
    if not a.act:
        raise kit.Stop("bad-arguments", "name at least one --act", status=2)
    q = Asked(a)
    # One part of the product is every act of it counted together; otherwise each act is counted on its own.
    act, by = ("", []) if together else ("event as act, ", ["act"])
    where = " and ".join(q.kept + [q.events(a.act)])

    def group(*more):
        return " group by " + ", ".join(by + list(more)) if by + list(more) else ""
    totals = {r.get("act", "together"): r for r in tool.ask(
        "select %s%s from events where %s%s limit %d" % (act, counts(q), where, group(), ROWS), q.values)
        if r.get("times")}
    kinds = {}
    if q.kind:
        for r in tool.ask("select %scoalesce(toString(%s), 'unknown') as kind, %s from events where %s%s "
                          "order by people desc limit %d" % (act, q.kind, counts(q), where, group("kind"), ROWS), q.values):
            kinds.setdefault(r.get("act", "together"), []).append(tidy(r, "kind"))
    rows = []
    for name in (["together"] if together else a.act):
        t = totals.get(name) or {}
        row = dict({"part" if together else "act": " + ".join(a.act) if together else name}, **tidy(t))
        row.update({"first-seen": t.get("first"), "last-seen": t.get("last"), "seen": bool(t), "by-kind": kinds.get(name, [])})
        rows.append(row)
    doc = base(a, q, rows=rows)
    doc["missing"] = ["no event at all in the period for: %s (it may not be measured)" % r.get("act", r.get("part"))
                      for r in rows if not r["seen"]]
    finish(doc, tool, q)


def read_flow(a, tool):
    if len(a.step) < 2 or a.within_days < 1:
        raise kit.Stop("bad-arguments", "a flow needs two or more --step, in order, and --within-days", status=2)
    q = Asked(a)
    steps = ", ".join("event = %s" % q.value(s) for s in a.step)
    kind = "max(coalesce(toString(%s), 'unknown'))" % q.kind if q.kind else "'all'"
    got = tool.ask(
        "select kind, reached, count() as people from (select person_id, %s as kind, "
        "windowFunnel(%d)(toDateTime(timestamp), %s) as reached from events where %s group by person_id) "
        "where reached > 0 group by kind, reached order by kind, reached limit %d"
        % (kind, a.within_days * 86400, steps, " and ".join(q.kept + [q.events(a.step)]), ROWS), q.values)
    rows, before = [], None
    for n, name in enumerate(a.step, 1):
        by = {}
        for r in got:
            if int(r["reached"]) >= n:   # whoever got further also got here
                by[r["kind"]] = by.get(r["kind"], 0) + int(r["people"])
        people = sum(by.values())
        rows.append({"step": n, "act": name, "people": people, "lost": None if before is None else before - people,
                     "by-kind": [{"kind": k_, "people": by[k_]} for k_ in sorted(by)] if q.kind else []})
        before = people
    doc = base(a, q, rows=rows)
    losses = [r for r in rows if r["lost"]]
    doc["loses-most"] = max(losses, key=lambda r: r["lost"])["step"] if losses else None
    doc["looked-at"]["within-days"] = a.within_days
    doc["cannot-tell"] += [
        "Someone who began in the last %d days of the period may not have had time to finish." % a.within_days,
        "A step that sends no event loses everybody on paper: check each step with the seen read before calling it abandoned.",
        "Accounts are not counted for a flow, only people.",
    ]
    if rows and not rows[0]["people"]:
        doc["missing"].append("nobody began the flow in the period: its first step may not be measured")
    finish(doc, tool, q)


def read_seen(a, tool):
    q = Asked(a)
    where = " and ".join(q.kept + ([q.events(a.act)] if a.act else []))
    got = tool.ask("select event as thing, %s from events where %s group by thing order by times desc limit 1000"
                   % (counts(q), where), q.values)
    rows = [dict({"thing": r["thing"]}, **dict(tidy(r), **{"first-seen": r.get("first"), "last-seen": r.get("last")})) for r in got]
    doc = base(a, q, rows=rows)
    doc["missing"] = ["never seen in the period: %s" % name for name in a.act if name not in {r["thing"] for r in rows}]
    doc["cannot-tell"].append("First seen on the period's first day means on that day or before it: nothing earlier was read.")
    finish(doc, tool, q)


def main():
    a = parse()
    if kit.day(a.last, "last day") < kit.day(a.first, "first day"):   # before the key is even looked for
        raise kit.Stop("no-window", "the period ends before it starts", status=2)
    tool = Tool(a)
    if a.read in ("reach", "acts"):
        read_acts(a, tool, together=a.read == "reach")
    else:
        {"flow": read_flow, "seen": read_seen}[a.read](a, tool)


if __name__ == "__main__":
    kit.run(READER, main)
