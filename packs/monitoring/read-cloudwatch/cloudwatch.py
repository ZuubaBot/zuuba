#!/usr/bin/env python3
"""cloudwatch.py: read production errors from Amazon CloudWatch. It only reads.

  cloudwatch.py proof    --region R --start S --end E --groups PREFIX...
  cloudwatch.py errors   (the same, and --leave-out FILE --account-field F...)
  cloudwatch.py failures --region R --start S --end E --groups PREFIX...
  cloudwatch.py history  --region R --end E --groups PREFIX... --service GROUP --signature TEXT

Everything about one project is an argument, taken from the profile entry's
`where`. The script runs Amazon's own command-line client, which holds the
sign-in; it never opens the client's files. It prints one JSON document in the
pack's form (README.md, "What every reader prints"). SKILL.md beside this file
says what each read is for and what each rule guards against.
"""

import concurrent.futures
import datetime as dt
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import readerkit as kit  # noqa: E402

READER = "read-cloudwatch"
FUNCTION_GROUPS = "/aws/lambda/"   # where the platform puts a function's log, unless told otherwise
# Levels as loggers write them. The tool compares exactly, so each case is spelt out.
LEVELS = [w for word in ("error", "fatal", "critical", "warn", "warning") for w in (word, word.capitalize(), word.upper())]
# For logs with no structure: plain patterns, each case spelt out (SKILL.md, "Rules this reader keeps").
WORDS = ["error", "Error", "ERROR", "exception", "Exception", "EXCEPTION", "Traceback", "fatal", "Fatal", "FATAL",
         "Task timed out", "Status: timeout", "Runtime[.]ExitError", "Runtime exited", "Process exited",
         "out of memory", "Out of Memory", "OutOfMemory", "oom-kill"]
CRASH = re.compile(r"Task timed out|Status: timeout|Runtime\.ExitError|Runtime exited|Process exited|"
                   r"[Oo]ut of [Mm]emory|OutOfMemory|oom-kill")
FIELD = re.compile(r"^@?[A-Za-z_][\w.]*$")
QUERY_MAX = 10000        # characters in one query; rows in one answer
GROUPS_PER_QUERY = 50
CANNOT_TELL = [
    "A crash on a phone or in a browser: this tool holds only what the servers logged.",
    "Where in the code a line was raised, and when an error was first ever seen: the tool keeps neither.",
    "Fields inside a line are read only from logs kept in the standard class, and only the first 200 of a line.",
]


def parse():
    p = kit.Parser(prog="cloudwatch.py")
    p.add_argument("read", choices=["proof", "errors", "failures", "history"])
    p.add_argument("--region", default="")
    p.add_argument("--start", default="")
    p.add_argument("--end", default="")
    p.add_argument("--groups", action="append", default=[], metavar="PREFIX")
    p.add_argument("--expect", type=int, default=0, help="at least this many log groups")
    p.add_argument("--structured", action="append", default=[], metavar="PREFIX")
    p.add_argument("--level-field", default="level")
    p.add_argument("--message-field", default="message")
    p.add_argument("--levels", default="", help="comma-separated, exactly as logged")
    p.add_argument("--status-field", default="")
    p.add_argument("--route-field", action="append", default=[])
    p.add_argument("--account-field", action="append", default=[])
    p.add_argument("--person-field", default="")
    p.add_argument("--leave-out", default="", metavar="FILE")
    p.add_argument("--service", default="")
    p.add_argument("--signature", default="")
    p.add_argument("--timezone", default="UTC")
    p.add_argument("--access", default="", metavar="FILE")
    p.add_argument("--max-rows", type=int, default=200)
    p.add_argument("--settle-minutes", type=int, default=10)
    p.add_argument("--wait-seconds", type=float, default=900)
    p.add_argument("--poll-seconds", type=float, default=2)
    a = p.parse_args()
    if not a.region.strip():
        # Never the client's own default: a region with nothing in it answers "nothing", which reads as health.
        raise kit.Stop("bad-arguments", "no --region given; the client's own default is never used", status=2)
    if not a.groups:
        raise kit.Stop("bad-arguments", "no --groups given: nowhere to read", status=2)
    for name in [a.level_field, a.message_field] + a.account_field + a.route_field + [f for f in (a.status_field, a.person_field) if f]:
        if not FIELD.match(name):
            raise kit.Stop("bad-arguments", "not a field name the tool accepts: %s" % name, status=2)
    return a


# --- finding the log groups --------------------------------------------------------

def discover(aws, a):
    """Every log group under the prefixes given, read live. Nothing there is a
    failure, never an empty answer."""
    groups, missing = {}, []
    for prefix in a.groups:
        found = aws.must("logs", "describe-log-groups", "--log-group-name-prefix", prefix).get("logGroups") or []
        if not found:
            missing.append("no log group begins with %s" % prefix)
        for g in found:
            groups[g["logGroupName"]] = g
    if not groups:
        raise kit.Stop("nothing-there", "no log group under %s in region %s" % (", ".join(a.groups), a.region),
                       "The region or the names are wrong, or this sign-in is for another account. "
                       "This is never a quiet day.")
    if a.expect and len(groups) < a.expect:
        missing.append("%d log groups found, at least %d expected" % (len(groups), a.expect))
    structured = sorted(g for g in groups if any(g.startswith(s) for s in a.structured))
    for g in structured:
        if (groups[g].get("logGroupClass") or "STANDARD") != "STANDARD":
            missing.append("%s is not kept in the standard class, so the tool reads no fields from its lines" % g)
    return sorted(groups), structured, [g for g in sorted(groups) if g not in structured], missing


# --- asking --------------------------------------------------------------------------

class Queries:
    """Start every query, then wait for them together. A query the tool turns
    down is recorded as unread; it is never waited on."""

    def __init__(self, aws, a, start, end):
        self.aws, self.a, self.start, self.end = aws, a, start, end
        self.live, self.done, self.unread, self.scanned, self.asked = [], {}, [], 0, set()

    def ask(self, name, groups, query):
        if not groups:
            return
        self.asked.add(name)
        for i in range(0, len(groups), GROUPS_PER_QUERY):
            part = groups[i:i + GROUPS_PER_QUERY]
            got, stop = self.aws.run("logs", "start-query", "--log-group-names", *part,
                                     "--start-time", str(int(self.start.timestamp())),
                                     "--end-time", str(int(self.end.timestamp())), "--query-string", query)
            if stop and stop.fault in ("signed-out", "no-access", "tool-missing"):
                raise stop
            qid = (got or {}).get("queryId")
            if not qid:
                self.unread.append({"what": name, "why": stop.error if stop else "the tool gave no query id"})
            else:
                self.live.append((name, qid))

    def wait(self):
        deadline = time.time() + self.a.wait_seconds
        for name, qid in self.live:
            while True:
                got, stop = self.aws.run("logs", "get-query-results", "--query-id", qid)
                status = (got or {}).get("status")
                if stop or status not in ("Scheduled", "Running") or time.time() > deadline:
                    break
                time.sleep(self.a.poll_seconds)
            if stop or status != "Complete":
                if status in ("Scheduled", "Running"):
                    self.aws.run("logs", "stop-query", "--query-id", qid)   # do not leave it scanning
                    status = "still running after %d seconds" % self.a.wait_seconds
                self.unread.append({"what": name, "why": stop.error if stop else "the query ended as %s" % status})
                continue
            stats = got.get("statistics") or {}
            self.scanned += int(stats.get("bytesScanned") or 0)
            rows = [{c.get("field"): c.get("value") for c in row} for row in got.get("results") or []]
            self.done.setdefault(name, []).append((rows, stats))
        return self.done

    def rows(self, name):
        return [r for rows, _ in self.done.get(name, []) for r in rows]


def service(log):
    """The tool names a log as account, colon, log group."""
    return (log or "").split(":", 1)[-1]


def when(ms):
    try:
        return kit.iso(dt.datetime.fromtimestamp(float(ms) / 1000.0, kit.UTC))
    except (TypeError, ValueError):
        return ms   # not the form asked for: pass on what the tool said


def number(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def leaving_out(a, ids):
    """The filter that drops the accounts given, and what to say about it. A
    line with none of the fields is kept. No accounts: no filter at all."""
    said = {"given": len(ids), "done": False, "by": [], "why": "none given"}
    if not ids:
        return "", said
    if not a.account_field:
        return "", dict(said, why="no field that carries the account was named")
    if any('"' in i or "\\" in i for i in ids):
        return "", dict(said, why="an identifier holds a quote or a backslash, which cannot be written safely in a query")
    listed = ", ".join(json.dumps(i) for i in ids)
    clause = "| filter not (%s)" % " or ".join("(ispresent(%s) and %s in [%s])" % (f, f, listed) for f in a.account_field)
    if len(clause) > QUERY_MAX - 1500:
        return "", dict(said, why="too many to fit in one query of %d characters" % QUERY_MAX)
    return clause, dict(said, done=True, by=list(a.account_field), why="")


def base(a, aws, start, end, **more):
    doc = kit.answer(READER, a.read, asked={"start": kit.iso(start), "end": kit.iso(end)},
                     covered={"start": kit.iso(start), "end": kit.iso(end)}, **more)
    doc["complete-through"] = kit.iso(min(end, kit.now() - dt.timedelta(minutes=a.settle_minutes)))
    doc["cannot-tell"] = list(CANNOT_TELL)
    return doc


def finish(doc, q, aws):
    doc["unread"] += q.unread
    doc["cost"] = {"requests": aws.calls, "scanned-bytes": q.scanned, "amount": None, "currency": None,
                   "note": "A query is charged for each gigabyte of log it scans, at the region's own price."}
    if q.asked and not q.done:
        doc.update(ok=False, fault="failed", error="no part of this read came back", fix="See unread.")
        kit.out(doc, 1)
    kit.out(doc)


# --- the reads -----------------------------------------------------------------------

def read_proof(a, aws):
    start, end = kit.window(a.start, a.end)
    who = aws.account()
    groups, structured, text, missing = discover(aws, a)
    q = Queries(aws, a, start, end)
    q.ask("lines with a level", structured,
          "filter ispresent(%s) | stats count() as n by @log, %s | limit %d" % (a.level_field, a.level_field, QUERY_MAX))
    if a.status_field:
        q.ask("requests that were refused", structured,
              "filter %s >= 400 and %s < 500 | stats count() as n by @log, %s | limit %d"
              % (a.status_field, a.status_field, a.status_field, QUERY_MAX))
    q.ask("lines of text", text, "filter @message like /[a-zA-Z]/ | stats count() as n by @log | limit %d" % QUERY_MAX)
    q.wait()
    rows, seen = [], set()
    for what, key in (("lines with a level", a.level_field), ("requests that were refused", a.status_field),
                      ("lines of text", None)):
        per = {}
        for r in q.rows(what):
            row = per.setdefault(service(r.get("@log")), {"service": service(r.get("@log")), "what": what, "count": 0, "values": {}})
            row["count"] += number(r.get("n")) or 0
            if key:
                row["values"][str(r.get(key))] = number(r.get("n")) or 0
        rows += [per[k] for k in sorted(per)]
        seen |= set(per)
    # Every kind of filter the error read uses must have matched something.
    proved = bool(q.asked) and all(sum(r["count"] for r in rows if r["what"] == w) > 0 for w in q.asked)
    missing += ["no line at all in the window: %s" % g for g in groups if g not in seen]
    doc = base(a, aws, start, end, rows=rows, missing=missing, proved=proved,
               **{"looked-at": dict(who, region=a.region, groups=groups, structured=structured)})
    doc["left-out"] = {"given": 0, "done": False, "by": [], "why": "a proof read counts everything"}
    finish(doc, q, aws)


def read_errors(a, aws):
    start, end = kit.window(a.start, a.end)
    ids = kit.leave_out(a.leave_out)
    who = aws.account()
    groups, structured, text, missing = discover(aws, a)
    clause, left = leaving_out(a, ids)
    levels = [w.strip() for w in a.levels.split(",") if w.strip()] or LEVELS
    counts = ", ".join(["count() as n"]
                       + (["countDistinct(%s) as accounts" % a.account_field[0]] if a.account_field else [])
                       + (["countDistinct(%s) as people" % a.person_field] if a.person_field else [])
                       + ["min(ms) as first", "max(ms) as last", "latest(@message) as sample"])
    q = Queries(aws, a, start, end)
    q.ask("errors by level", structured,
          "fields toMillis(@timestamp) as ms | filter %s in [%s] %s | stats %s by @log, %s, %s | sort n desc | limit %d"
          % (a.level_field, ", ".join(json.dumps(v) for v in levels), clause, counts, a.level_field, a.message_field, QUERY_MAX))
    if a.status_field:
        by = ", ".join(["@log", a.status_field] + a.route_field)
        q.ask("requests that failed", structured,
              "fields toMillis(@timestamp) as ms | filter %s >= 500 %s | stats %s by %s | sort n desc | limit %d"
              % (a.status_field, clause, counts, by, QUERY_MAX))
    q.ask("errors in text", text,
          "fields toMillis(@timestamp) as ms, @log, @message | filter %s %s | sort @timestamp desc | limit %d"
          % (" or ".join("@message like /%s/" % w for w in WORDS), clause, QUERY_MAX))
    q.wait()
    merged = {}

    def add(svc, level, by, message, n, r, crash):
        sig = kit.signature(message)
        row = merged.setdefault((svc, level, sig), {
            "service": svc, "level": level, "crash": False, "by": by, "signature": sig, "place": None, "own-code": None,
            "id": None, "count": 0, "accounts": None, "people": None, "first": None, "last": None, "born": None,
            "sample": str(r.get("sample") or r.get("@message") or message)[:2000], "merged": 0})
        row["count"] += n
        row["merged"] += 1
        row["crash"] = row["crash"] or crash
        for key in ("accounts", "people"):   # distinct counts cannot be added up: the largest is a floor
            if number(r.get(key)) is not None:
                row[key] = max(row[key] or 0, number(r.get(key)))
        first, last = when(r.get("first") or r.get("ms")), when(r.get("last") or r.get("ms"))
        row["first"] = min((x for x in (row["first"], first) if x), default=None)
        row["last"] = max((x for x in (row["last"], last) if x), default=None)

    for r in q.rows("errors by level"):
        level, message = str(r.get(a.level_field)), r.get(a.message_field) or r.get("sample") or ""
        add(service(r.get("@log")), level, "level", message, number(r.get("n")) or 0, r,
            level.lower() == "fatal" or bool(CRASH.search(str(r.get("sample") or message))))
    for r in q.rows("requests that failed"):
        said = " ".join(["answered", str(r.get(a.status_field))] + [str(r.get(f) or "") for f in a.route_field]).strip()
        add(service(r.get("@log")), str(r.get(a.status_field)), "status", said, number(r.get("n")) or 0, r, False)
    for r in q.rows("errors in text"):
        add(service(r.get("@log")), "text", "text", r.get("@message") or "", 1, r, bool(CRASH.search(r.get("@message") or "")))
    for rows, stats in q.done.get("errors in text", []):
        if len(rows) >= QUERY_MAX or (number(stats.get("recordsMatched")) or 0) > len(rows):
            q.unread.append({"what": "errors in text, in full",
                             "why": "%s lines matched and one read returns %d: these counts are a floor; read a shorter window"
                                    % (number(stats.get("recordsMatched")) or "more", len(rows))})
    rows, dropped = kit.keep_rows(list(merged.values()), a.max_rows, lambda r: r["crash"])
    if dropped:
        missing.append("%d rows with the smallest counts were dropped to keep to %d; no crash was dropped" % (dropped, a.max_rows))
    doc = base(a, aws, start, end, rows=rows, missing=missing,
               **{"looked-at": dict(who, region=a.region, groups=groups, structured=structured,
                                    levels=levels, text="matched on words, since these logs have no level"),
                  "left-out": left})
    finish(doc, q, aws)


def read_failures(a, aws):
    start, end = kit.window(a.start, a.end)
    who = aws.account()
    groups, _, _, missing = discover(aws, a)
    functions = [g[len(FUNCTION_GROUPS):] for g in groups if g.startswith(FUNCTION_GROUPS)]
    span = (end - start).total_seconds()
    old = (kit.now() - start).days
    period = 300 if span <= 1440 * 300 and old < 63 else 3600
    if span / period > 1440:
        raise kit.Stop("bad-arguments", "the window is too long for one read of the platform's counts (60 days)", status=2)

    def total(fn, metric):
        got, stop = aws.run("cloudwatch", "get-metric-statistics", "--namespace", "AWS/Lambda", "--metric-name", metric,
                            "--dimensions", "Name=FunctionName,Value=%s" % fn, "--start-time", kit.iso(start),
                            "--end-time", kit.iso(end), "--period", str(period), "--statistics", "Sum")
        if stop:
            return fn, metric, None, stop
        points = got.get("Datapoints") or []
        return fn, metric, (int(sum(p.get("Sum") or 0 for p in points)) if points else None), None

    seen, unread = {}, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        jobs = [pool.submit(total, fn, m) for fn in functions for m in ("Invocations", "Errors", "Throttles")]
        for job in jobs:
            fn, metric, value, stop = job.result()
            if stop and stop.fault in ("signed-out", "no-access", "tool-missing", "not-allowed"):
                raise stop
            if stop:
                unread.append({"what": "%s of %s" % (metric, fn), "why": stop.error})
            seen.setdefault(fn, {})[metric] = value
    rows = []
    for fn in functions:
        m = seen.get(fn, {})
        row = {"service": FUNCTION_GROUPS + fn, "function": fn, "runs": m.get("Invocations"), "failed": m.get("Errors") or 0,
               "turned-away": m.get("Throttles") or 0, "never-ran": m.get("Invocations") is None}
        if row["failed"] or row["turned-away"] or row["never-ran"]:
            rows.append(row)
    doc = base(a, aws, start, end, rows=rows, missing=missing,
               **{"looked-at": dict(who, region=a.region, functions=len(functions),
                                    healthy=len(functions) - len(rows), **{"period-seconds": period})})
    doc["unread"] = unread
    doc["left-out"] = {"given": 0, "done": False, "by": [],
                       "why": "the platform's counts carry no account; pin each on an account through its log lines"}
    doc["cannot-tell"] += [
        "Only functions whose log is under %s are counted. A server that restarted, or a container that was stopped, is not." % FUNCTION_GROUPS,
        "A run turned away is counted as neither a run nor a failure, so it shows only under turned-away.",
        "The platform dates a run by when it began and reports it when it ends: a run still going is not counted yet.",
    ]
    if not functions:
        doc["cannot-tell"].append("No function's log was found under the prefixes given, so nothing was counted.")
    doc["cost"] = {"requests": aws.calls, "amount": None, "currency": None,
                   "note": "Each request for a count is charged once the account's free requests are used up."}
    if functions and len(unread) >= 3 * len(functions):
        doc.update(ok=False, fault="failed", error="no count came back", fix="See unread.")
        kit.out(doc, 1)
    kit.out(doc)


def read_history(a, aws):
    end = kit.instant(a.end, "end")
    start = end - dt.timedelta(days=14)
    if not a.service or not a.signature:
        raise kit.Stop("bad-arguments", "history needs --service and --signature", status=2)
    # Search for the longest stretch of the signature that never changes.
    pieces = [p.strip() for p in re.split(r"<[a-z]+>|[\"\\]", a.signature)]
    literal = max(pieces, key=len) if pieces else ""
    if len(literal) < 8:
        raise kit.Stop("bad-arguments", "the signature has no fixed stretch of 8 characters to search for", status=2)
    try:
        import zoneinfo
        zone = zoneinfo.ZoneInfo(a.timezone)
    except Exception:
        raise kit.Stop("bad-arguments", "not a time zone: %s" % a.timezone, status=2)
    who = aws.account()
    groups, _, _, missing = discover(aws, a)
    if a.service not in groups:
        raise kit.Stop("nothing-there", "%s is not among the log groups found" % a.service,
                       "Give the service exactly as an error row names it.")
    clause, left = leaving_out(a, kit.leave_out(a.leave_out))
    q = Queries(aws, a, start, end)
    q.ask("history", [a.service],
          'fields formatDate(@timestamp, "%%Y-%%m-%%d", "%s") as day | filter @message like %s %s '
          '| stats count() as n by day | sort day asc | limit 100' % (a.timezone, json.dumps(literal), clause))
    q.wait()
    counted = {r.get("day"): number(r.get("n")) or 0 for r in q.rows("history")}
    last = end.astimezone(zone).date()
    days = [(last - dt.timedelta(days=n)).isoformat() for n in range(13, -1, -1)]
    doc = base(a, aws, start, end, rows=[{"day": d, "count": counted.get(d, 0)} for d in days], missing=missing,
               **{"looked-at": dict(who, region=a.region, groups=[a.service], searched=literal, timezone=a.timezone),
                  "left-out": left})
    doc["complete-through"] = (last - dt.timedelta(days=1)).isoformat()   # the newest day is still filling
    finish(doc, q, aws)


def main():
    a = parse()
    aws = kit.Aws(a.region, a.access or None)
    {"proof": read_proof, "errors": read_errors, "failures": read_failures, "history": read_history}[a.read](a, aws)


if __name__ == "__main__":
    kit.run(READER, main)
