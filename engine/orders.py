"""orders: the manager's orders to another machine, carried out by that machine's watcher.

The manager runs on the machine that holds the lease. To start a worker on
another machine, read its load or the sessions waiting there, or pass the
owner's session command on, it posts an order on refs.ORDERS_PREFIX +
<machine> (`zuuba remote`). That machine's watcher, which has no AI in it,
carries the order out with the engine's own commands on its next pass, or
within LISTEN_S while it listens between passes, and posts the answer on
refs.RESULTS_PREFIX + <machine>. Each pass on a machine that stands by also
posts what waits there under "pending", so the manager reads it without a
round trip. No session passes messages between machines, so no AI tool has to
be up, or able to reach the other machine, for an order to get there.

Trust: only the lease holder's own install posts. The watcher carries an order
out only while the lease it reads still names the machine, the install and
the term that posted it, and only within EXPIRY_S of the order being posted;
anything else is answered as refused. The ids it takes are written to
orders.json in Zuuba's home before each one runs, so an order never runs
twice, even when the watcher stops between running it and taking it off the ref.

What crosses on these refs: the order's own fields, a brief (it is on the
ledger item already), a resume message, the owner's session command, and the
engine's answers, each capped. Never a transcript or a local path.
"""

import datetime as dt
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time

import refs
from base import fail, now_utc, out, read_json

OPS = ("spawn", "load", "pending", "ack", "resume", "stop", "desktop")
SPAWN_JOBS = ("plan", "build", "review", "procedure", "log_reading", "research")
SIZES = ("small", "standard", "hard")
EXPIRY_S = 15 * 60          # an order not taken by then is refused, and dropped by the next post
FUTURE_S = 5 * 60           # two machines' clocks may disagree a little, never by this much
MAX_ORDERS = 20             # waiting on one machine at once; more means its watcher is not taking them
MAX_RESULTS = 20            # answers kept on one machine's results ref
MAX_BRIEF = 64 * 1024       # bytes of brief in one spawn order
MAX_TEXT = 8 * 1024         # bytes of a resume message, or of the owner's session command
MAX_ANSWER = 32 * 1024      # one answer, as posted
MAX_SNAPSHOT = 48 * 1024    # what waits on a machine, as posted
POLL_S = 5                  # how often `remote` looks for its answer
LISTEN_S = 15               # how often a listening watcher looks for new orders
DESKTOP_WAIT_S = 45         # how long the owner's session command waits for the other machine
KEEP_S = 6 * 3600           # how long a taken id, or an unconfirmed session command, is remembered
ENGINE_TIMEOUT_S = 300
ENGINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zuuba.py")
ORDER_ID = re.compile(r"^[a-z0-9]{1,24}$")
ACK_PAIR = re.compile(r"^[A-Za-z0-9][^\s=]*=\S+$")


def ref_name(machine):
    return re.sub(r"[^a-z0-9-]", "-", str(machine).lower()) or "unnamed"


def _age_s(at, now):
    try:
        return (now - dt.datetime.fromisoformat(str(at))).total_seconds()
    except (ValueError, TypeError):   # unparseable, or a timestamp with no zone
        return float("inf")


def _private_write(path, data):
    """Whole or not at all, readable by this user alone: briefs and answers pass through."""
    tmp = "%s.%d.tmp" % (path, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def holds_lease(ctx, lease):
    """Is this install the one the lease names? Only it may give orders."""
    mine = ctx.state().get("install_id")
    return bool(lease) and lease.get("holder") == ctx.name and bool(mine) and lease.get("holder_install") == mine


def find_result(data, oid):
    for row in (data or {}).get("results") or []:
        if isinstance(row, dict) and row.get("id") == oid:
            return row
    return None


# --- the machine in charge: posting, and reading the answer ---------------------------

def post(ctx, machine, op, args):
    """Post one order for `machine`: {"ok": True, "id"} or {"ok": False,
    "error"}. Raises RuntimeError when origin can't be reached."""
    if op not in OPS:
        return {"ok": False, "error": "%s is not an order a machine takes (%s)" % (op, ", ".join(OPS))}
    _, lease = refs.read(ctx.checkout, refs.LEASE)
    if not holds_lease(ctx, lease):
        return {"ok": False, "error": "only the machine running Zuuba gives orders to another machine, and %s does "
                                      "not (the lease is with %s)" % (ctx.name, (lease or {}).get("holder") or "nobody")}
    now = now_utc()
    order = {"id": "o" + secrets.token_hex(4), "op": op, "args": args, "from": ctx.name,
             "install": lease["holder_install"], "term": lease.get("term"), "at": now.isoformat()}
    if len(json.dumps(order).encode("utf-8")) > MAX_BRIEF + MAX_TEXT:
        return {"ok": False, "error": "the order is too large to send to another machine"}
    name = ref_name(machine)
    for _attempt in range(5):
        sha, data = refs.read_orders(ctx.checkout, name)
        waiting = [o for o in (data or {}).get("orders") or []
                   if isinstance(o, dict) and _age_s(o.get("at"), now) < EXPIRY_S]
        if len(waiting) >= MAX_ORDERS:
            return {"ok": False, "error": "%d orders already wait on %s and none has been taken: its watcher is not "
                                          "running (zuuba up there starts it)" % (len(waiting), machine)}
        if refs.write_orders(ctx.checkout, name, sha, {"orders": waiting + [order]}):
            return {"ok": True, "id": order["id"], "machine": machine, "op": op}
    return {"ok": False, "error": "the orders for %s kept changing while posting; try again" % machine}


def wait_result(ctx, machine, oid, wait_s):
    """The answer to order `oid` once `machine` posts it, looking every POLL_S
    seconds for up to `wait_s`; None when it has not come by then."""
    ref = refs.RESULTS_PREFIX + ref_name(machine)
    deadline = time.monotonic() + max(0, wait_s)
    seen = None
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        time.sleep(min(POLL_S, left))
        try:
            sha = refs.peek(ctx.checkout, ref)
            if sha and sha != seen:
                seen = sha
                hit = find_result(refs.read_results(ctx.checkout, ref_name(machine))[1], oid)
                if hit:
                    return hit
        except RuntimeError:
            continue   # origin did not answer this time: look again


def result_of(ctx, machine, oid):
    """An answer posted earlier, or why there is none."""
    _, data = refs.read_results(ctx.checkout, ref_name(machine))
    hit = find_result(data, oid)
    if hit:
        return dict(hit, machine=machine)
    _, waiting = refs.read_orders(ctx.checkout, ref_name(machine))
    if any(isinstance(o, dict) and o.get("id") == oid for o in (waiting or {}).get("orders") or []):
        return {"ok": True, "queued": True, "id": oid, "machine": machine, "note": "%s has not taken it yet" % machine}
    return {"ok": False, "id": oid, "machine": machine,
            "error": "no answer for %s on %s: answers are kept for its last %d orders, and an order not taken within "
                     "%d min is dropped" % (oid, machine, MAX_RESULTS, EXPIRY_S // 60)}


def cached_pending(ctx, machine, checked_in_s):
    """What waits on `machine` as its watcher last posted it, with no order sent."""
    _, data = refs.read_results(ctx.checkout, ref_name(machine))
    snap = (data or {}).get("pending")
    found = {"ok": True, "machine": machine, "cached": True, "checked_in_s": checked_in_s}
    if not isinstance(snap, dict):
        return dict(found, waiting=[], at=None,
                    note="%s has posted nothing yet: zuuba remote %s pending asks it directly" % (machine, machine))
    age = _age_s(snap.get("at"), now_utc())
    found.update(snap)
    found.update(machine=machine, cached=True, age_s=None if age == float("inf") else round(age))
    return found


def remember_control(ctx, machine, oid, title, action):
    """A session command sent to another machine that has not answered yet,
    so the owner's next `session progress` can say what it answered."""
    path = ctx.path("orders-sent.json")
    sent = read_json(path)
    sent[oid] = {"machine": machine, "title": title, "action": action, "at": now_utc().isoformat()}
    _private_write(path, sent)


def describe_control(machine, result):
    """One line for the owner: what another machine did with their session command."""
    answer = result.get("answer") if isinstance(result.get("answer"), dict) else {}
    if result.get("refused"):
        return "%s did not act on it: %s" % (machine, result["refused"])
    if answer.get("reply"):
        return "%s: %s" % (machine, answer["reply"])
    return "%s could not do it: %s" % (machine, answer.get("error") or "it gave no reason")


def confirmed_controls(ctx):
    """Lines for the owner, each once: what other machines answered to session
    commands that were still unanswered when the owner was last told."""
    path = ctx.path("orders-sent.json")
    sent = read_json(path)
    if not sent:
        return []
    now, lines, keep, posted = now_utc(), [], {}, {}
    for oid, rec in sent.items():
        if not isinstance(rec, dict) or _age_s(rec.get("at"), now) >= KEEP_S:
            continue
        machine = str(rec.get("machine"))
        if machine not in posted:
            try:
                posted[machine] = refs.read_results(ctx.checkout, ref_name(machine))[1] or {}
            except RuntimeError:
                posted[machine] = None
        hit = find_result(posted[machine], oid) if posted[machine] is not None else None
        if hit:
            lines.append(describe_control(machine, hit))
        elif posted[machine] is not None and _age_s(rec.get("at"), now) >= EXPIRY_S + FUTURE_S:
            lines.append('%s never took your %s for "%s", so nothing was done there: its watcher is not running.'
                         % (machine, rec.get("action"), rec.get("title")))
        else:
            keep[oid] = rec
    if keep != sent:
        _private_write(path, keep)
    return lines


# --- the machine that stands by: carrying orders out ----------------------------------

def refusal(order, lease, now):
    """Why this machine must not carry `order` out, or None."""
    if not isinstance(order.get("id"), str) or not ORDER_ID.match(order["id"]):
        return "its id is not one Zuuba makes"
    if order.get("op") not in OPS:
        return "%r is not an order a machine takes" % order.get("op")
    if not lease or not lease.get("holder_install"):
        return "no machine holds the lease under an install of its own, so no machine may give orders"
    if (order.get("from"), order.get("term")) != (lease.get("holder"), lease.get("term")):
        return "it came from %s (term %s), which does not run Zuuba now (%s does, term %s)" % (
            order.get("from"), order.get("term"), lease.get("holder"), lease.get("term"))
    if order.get("install") != lease.get("holder_install"):
        return "it came from an install of %s other than the one that holds the lease" % order.get("from")
    age = _age_s(order.get("at"), now)
    if age >= EXPIRY_S or age < -FUTURE_S:
        return "it was posted at %s; an order is taken within %d min or not at all" % (order.get("at"), EXPIRY_S // 60)
    return None


def _book(ctx):
    """This machine's record of the orders it has taken, by id, and of the last
    snapshot of waiting sessions it posted."""
    book = read_json(ctx.path("orders.json"))
    now = now_utc()
    done = {oid: rec for oid, rec in (book.get("done") or {}).items()
            if isinstance(rec, dict) and _age_s(rec.get("at"), now) < KEEP_S}
    return {"done": done, "pending_digest": book.get("pending_digest")}


def _save_book(ctx, book):
    _private_write(ctx.path("orders.json"), book)


def _engine(ctx, *argv):
    """Run one engine command here, as the watcher's own subprocess: its JSON answer."""
    try:
        p = subprocess.run([sys.executable, ENGINE, "--checkout", ctx.checkout] + list(argv), cwd=ctx.checkout,
                           env=dict(os.environ, ZUUBA_HOME=ctx.home), capture_output=True, text=True,
                           timeout=ENGINE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "zuuba %s gave no answer within %d s" % (argv[0], ENGINE_TIMEOUT_S)}
    try:
        answer = json.loads(p.stdout)
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        answer = {"ok": False, "error": (p.stderr or p.stdout).strip()[-300:] or "zuuba %s gave no answer" % argv[0]}
    return answer


def _worker(ctx, name):
    if not isinstance(name, str) or not ctx.worker_re.match(name):
        raise ValueError("%r is not one of this project's worker names" % (name,))
    return name


def _text(value, limit, what):
    if not isinstance(value, str) or not value.strip() or len(value.encode("utf-8")) > limit:
        raise ValueError("%s must be text of at most %d KB" % (what, limit // 1024))
    return value


def _spawn(ctx, oid, args):
    name = _worker(ctx, args.get("name"))
    brief = _text(args.get("brief"), MAX_BRIEF, "the brief")
    job, size, driver = args.get("job") or "build", args.get("size") or "standard", args.get("driver")
    if job not in SPAWN_JOBS or size not in SIZES:
        raise ValueError("a job is one of %s and a size one of %s" % (", ".join(SPAWN_JOBS), ", ".join(SIZES)))
    argv = ["spawn", name, "--job=" + job, "--size=" + size]
    if driver:
        if not isinstance(driver, str) or not re.match(r"^[a-z0-9-]+$", driver):
            raise ValueError("%r is not a driver's name" % (driver,))
        argv.append("--driver=" + driver)
    os.makedirs(ctx.path("briefs"), exist_ok=True)
    path = ctx.path("briefs", "order-%s.md" % oid)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(brief)
    try:
        return _engine(ctx, *(argv + ["--brief=" + path]))   # spawn keeps its own copy under the worker's name
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _desktop(ctx, args):
    import desktop_commands   # it posts orders itself: imported here, not at the top

    command = desktop_commands.parse(_text(args.get("text"), MAX_TEXT, "the session command"))
    if command is None:
        raise ValueError("that is not a session command")
    return {"ok": True, "reply": desktop_commands.reply(ctx, command, forward=False)}


def execute(ctx, order):
    """Carry out one order with the engine's own commands: the answer, as a dict."""
    op, args = order.get("op"), order.get("args") if isinstance(order.get("args"), dict) else {}
    try:
        if op == "spawn":
            return _spawn(ctx, order["id"], args)
        if op == "load":
            load, budget = _engine(ctx, "load"), _engine(ctx, "budget")
            return {"ok": load.get("ok", True) is not False and budget.get("ok", True) is not False,
                    "load": load, "budget": budget}
        if op == "pending":
            return _engine(ctx, "pending", "--peek")   # never marks anything seen: only an ack does
        if op == "ack":
            pairs = args.get("pairs")
            if not isinstance(pairs, list) or not pairs or len(pairs) > 50 or not all(
                    isinstance(p, str) and ACK_PAIR.match(p) for p in pairs):
                raise ValueError("ack takes up to 50 pairs of ID=KEY")
            return _engine(ctx, "pending", "--ack", *pairs)
        if op == "resume":
            name = _worker(ctx, args.get("name"))
            return _engine(ctx, "resume", name, "--message=" + _text(args.get("message"), MAX_TEXT, "the message"))
        if op == "stop":
            return _engine(ctx, "stop", _worker(ctx, args.get("name")))
        if op == "desktop":
            return _desktop(ctx, args)
    except ValueError as error:
        return {"ok": False, "error": str(error)}
    return {"ok": False, "error": "%r is not an order a machine takes" % (op,)}


def _no_paths(answer):
    """An answer without this machine's local paths in it."""
    answer = {k: v for k, v in answer.items() if k not in ("cwd", "brief")}
    if isinstance(answer.get("waiting"), list):
        answer["waiting"] = [{k: v for k, v in row.items() if k != "cwd"} if isinstance(row, dict) else row
                             for row in answer["waiting"]]
    return answer


def _size(value):
    return len(json.dumps(value).encode("utf-8"))


def fit(answer, limit):
    """The answer as it may go on a ref: no local paths, and at most `limit` bytes."""
    answer = _no_paths(answer if isinstance(answer, dict) else {"ok": False, "error": "no answer"})
    if _size(answer) <= limit:
        return answer
    rows = answer.get("waiting")
    if isinstance(rows, list):
        short = []
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("ask"), dict) and isinstance(row["ask"].get("text"), str):
                row = dict(row, ask=dict(row["ask"], text=row["ask"]["text"][-600:]))
            short.append(row)
        kept = []
        for row in short:
            if _size(dict(answer, waiting=kept + [row], trimmed=True, more=len(short))) > limit:
                break
            kept.append(row)
        return dict(answer, waiting=kept, trimmed=True, more=len(short) - len(kept))
    if isinstance(answer.get("reply"), str):
        return dict(answer, reply=answer["reply"][:limit // 8] + " ...", trimmed=True)
    small = {k: v for k, v in answer.items()
             if isinstance(v, (bool, int, float)) or v is None or (isinstance(v, str) and len(v) <= 300)}
    return dict(small, trimmed=True, note="the rest of the answer was too long to carry between machines")


def _result(order, answer, refused=None):
    row = {"id": order["id"], "op": order.get("op"), "ok": bool(answer.get("ok")), "answer": fit(answer, MAX_ANSWER),
           "at": now_utc().isoformat()}
    if refused:
        row["refused"] = refused
    return row


def _publish(ctx, me, new, pending=None):
    """Post answers (and a snapshot of what waits here) on this machine's results ref."""
    ids = {row["id"] for row in new}
    for _attempt in range(5):
        sha, data = refs.read_results(ctx.checkout, me)
        data = data or {}
        old = [row for row in data.get("results") or [] if isinstance(row, dict)]
        if pending is None and all(row in old for row in new):
            return True   # already there: an earlier pass posted them
        value = {"results": ([row for row in old if row.get("id") not in ids] + new)[-MAX_RESULTS:]}
        snap = pending if pending is not None else data.get("pending")
        if snap is not None:
            value["pending"] = snap
        if refs.write_results(ctx.checkout, me, sha, value):
            return True
    return False


def _remove(ctx, me, ids):
    """Take the orders answered (and anything that is not an order) off this machine's orders ref."""
    for _attempt in range(5):
        sha, data = refs.read_orders(ctx.checkout, me)
        orders = (data or {}).get("orders") or []
        kept = [o for o in orders if isinstance(o, dict) and isinstance(o.get("id"), str) and o["id"] not in ids]
        if len(kept) == len(orders):
            return True
        if refs.write_orders(ctx.checkout, me, sha, {"orders": kept}):
            return True
    return False


def _summary(results):
    return [{"id": r["id"], "op": r.get("op"), "ok": r.get("ok"), **({"refused": True} if r.get("refused") else {})}
            for r in results]


def service(ctx, lease=None):
    """Carry out the orders waiting for this machine, each at most once, and
    post their answers. `lease` is the one this pass read (read here when
    None). Returns {"ok", "taken": [{"id", "op", "ok"}]}; never raises."""
    try:
        return _service(ctx, lease)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        return {"ok": False, "error": str(error)[:200]}


def _service(ctx, lease):
    me = ref_name(ctx.name)
    _, data = refs.read_orders(ctx.checkout, me)
    orders = (data or {}).get("orders") or []
    if not orders:
        return {"ok": True, "taken": []}
    if lease is None:
        _, lease = refs.read(ctx.checkout, refs.LEASE)
    now = now_utc()
    book = _book(ctx)
    done, results, answered = book["done"], [], set()
    for order in orders:
        if not isinstance(order, dict) or not isinstance(order.get("id"), str):
            continue   # nothing to answer it by: taken off the ref below
        oid = order["id"]
        answered.add(oid)
        rec = done.get(oid)
        if rec is None:
            why = refusal(order, lease, now)
            if why:
                result = _result(order, {"ok": False, "error": "refused: " + why}, refused=why)
            else:
                done[oid] = {"at": now.isoformat(), "result": None}
                _save_book(ctx, book)   # before it runs: a watcher stopped mid-way never runs it again
                result = _result(order, execute(ctx, order))
            done[oid] = {"at": now.isoformat(), "result": result}
            _save_book(ctx, book)
        elif rec.get("result") is None:
            result = _result(order, {"ok": False, "error": "%s stopped while carrying this out, so it may be half "
                                                           "done: check before ordering it again" % ctx.name})
            rec["result"] = result
            _save_book(ctx, book)
        else:
            result = rec["result"]
        results.append(result)
    if results and not _publish(ctx, me, results):
        return {"ok": False, "error": "could not post the answers; the next pass posts them", "taken": _summary(results)}
    _remove(ctx, me, answered)
    return {"ok": True, "taken": _summary(results)}


def publish_pending(ctx):
    """Post what waits on this machine (`pending --peek`: marks nothing seen)
    when it differs from what was posted last. Says what it did."""
    answer = _engine(ctx, "pending", "--peek")
    if not answer.get("ok"):
        return "unavailable"
    snap = fit(answer, MAX_SNAPSHOT)
    digest = hashlib.sha1(json.dumps(snap, sort_keys=True).encode("utf-8")).hexdigest()
    book = _book(ctx)
    if book.get("pending_digest") == digest:
        return "unchanged"
    if not _publish(ctx, ref_name(ctx.name), [], pending=dict(snap, at=now_utc().isoformat())):
        return "not posted"
    book["pending_digest"] = digest
    _save_book(ctx, book)
    return "posted"


def stand_by(ctx, lease):
    """A watch pass on a machine that stands by: carry out its orders, then
    post what waits here. The keys go into the watch's answer."""
    found = {"orders": service(ctx, lease)}
    try:
        found["pending_snapshot"] = publish_pending(ctx)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        found["pending_snapshot"] = "unavailable"
    return found


class Listener:
    """A machine that stands by, between scheduled passes: one cheap look at
    its orders ref every LISTEN_S, and a pass of service() only when the ref
    has moved since the last look."""

    def __init__(self, ctx):
        self.ctx, self.ref = ctx, refs.ORDERS_PREFIX + ref_name(ctx.name)
        self.next_at = time.monotonic() + LISTEN_S
        try:
            self.sha = refs.peek(ctx.checkout, self.ref)
        except RuntimeError:
            self.sha = None

    def tick(self):
        """Call with the watch lock held. What service() did, or None when it
        was not due or nothing moved. Never raises."""
        if time.monotonic() < self.next_at:
            return None
        self.next_at = time.monotonic() + LISTEN_S
        try:
            sha = refs.peek(self.ctx.checkout, self.ref)
        except RuntimeError:
            return None
        if sha == self.sha:
            return None
        self.sha = sha
        return service(self.ctx) if sha else None


# --- `zuuba remote` ---------------------------------------------------------------

def _cli_args(ctx, args):
    """The order's arguments from the command line; bad usage exits 2."""
    op, words = args.op, list(args.args or [])

    def one(what):
        if len(words) != 1:
            fail("%s takes %s" % (op, what), 2)
        return words[0]
    if op == "spawn":
        name = one("the worker's name")
        if not ctx.worker_re.match(name):
            fail("worker names look like %s-w-<issue>-<words> (got %r)" % (ctx.slug, name), 2)
        if not args.brief or not os.path.isfile(args.brief):
            fail("--brief names the brief file", 2)
        with open(args.brief, encoding="utf-8") as fh:
            brief = fh.read()
        if len(brief.encode("utf-8")) > MAX_BRIEF:
            fail("the brief is larger than the %d KB one order may carry" % (MAX_BRIEF // 1024), 2)
        found = {"name": name, "brief": brief, "job": args.job, "size": args.size}
        if args.driver:
            found["driver"] = args.driver
        return found
    if op in ("load", "pending"):
        if words:
            fail("%s takes nothing more" % op, 2)
        return {}
    if op == "ack":
        if not words or not all(ACK_PAIR.match(w) for w in words):
            fail("ack takes the ID=KEY pairs to mark seen", 2)
        return {"pairs": words}
    if op == "resume":
        name = one("the worker's name")
        if not args.message:
            fail("--message is what to tell it", 2)
        return {"name": name, "message": args.message}
    if op == "stop":
        return {"name": one("the worker's name")}
    text = " ".join(words) if words else sys.stdin.read()   # desktop: the owner's own message
    return {"text": text.strip()}


def cmd_remote(ctx, args):
    import failover   # it imports this module: imported here, not at the top

    machine = args.machine
    if ref_name(machine) == ref_name(ctx.name):
        fail("%s is this machine: run the command itself here" % ctx.name, 2)
    if args.op == "result":
        if len(args.args or []) != 1:
            fail("result takes the order's id", 2)
        out(ctx.answer(result_of(ctx, machine, args.args[0])))
        return
    hosts = {h["host"]: h["age_s"] for h in failover.checked_in(ctx, now_utc(), ctx.state().get("install_id"))}
    if args.op == "pending" and args.cached:
        out(ctx.answer(cached_pending(ctx, machine, hosts.get(machine))))
        return
    if machine not in hosts:
        named = ", ".join(sorted(hosts)) or "none"
        out(ctx.answer({"ok": False, "machine": machine,
                        "error": "%s has not checked in within %d min, so nothing there would take the order (its "
                                 "watcher is not running: zuuba up there starts it). Machines that have: %s"
                                 % (machine, ctx.stale_s // 60, named)}))
        return
    posted = post(ctx, machine, args.op, _cli_args(ctx, args))
    if not posted["ok"]:
        out(ctx.answer(posted))
        return
    result = wait_result(ctx, machine, posted["id"], args.wait)
    if result is None:
        out(ctx.answer({"ok": True, "queued": True, "id": posted["id"], "machine": machine, "op": args.op,
                        "note": "no answer within %d s: zuuba remote %s result %s reads it later"
                                % (args.wait, machine, posted["id"])}))
        return
    out(ctx.answer(dict(result, machine=machine)))
