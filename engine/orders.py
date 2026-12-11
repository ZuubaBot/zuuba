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

What is on these refs is ciphertext only (seal.py), sealed with a key derived
from the chat channel's secret: each of the owner's machines saved it at
`zuuba up`, and it never goes to the code host. Whoever holds that secret can
write an order; on top of that, the watcher carries one out only while the
lease it reads still names the machine, install and term that posted it, only
when the order names this machine's own install, and only within EXPIRY_S of
its posting. A document that does not open is never carried out or answered:
it is logged once and left until the next write replaces it. A machine without
the secret neither posts nor serves.

The ids the watcher takes are written to orders.json in Zuuba's home before
each order runs, so an order never runs twice, even when the watcher stops
between running it and taking it off the ref.

Sealed, an answer keeps the text the manager needs (a waiting session's
question), but never a local path, at any depth. The refs keep no history,
but a commit taken off one may still be fetched by its id from a code host
that keeps unreachable commits: sealing is what protects those too.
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

import order_ssh
import refs
import seal
import workers
from base import fail, now_utc, out, read_json

OPS = ("spawn", "load", "pending", "ack", "resume", "resume-session", "stop", "desktop")
SPAWN_JOBS = ("plan", "build", "review", "procedure", "log_reading", "research", "fix")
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
MIN_ORDER_S = 30            # no order is started with less time than this before the watcher must be done
DESKTOP_WAIT_S = 45         # how long the owner's session command waits for the other machine
KEEP_S = 6 * 3600           # how long a taken id, or an unconfirmed session command, is remembered
ENGINE_TIMEOUT_S = 120      # the longest one engine command may run for an order
ENGINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zuuba.py")
ORDER_ID = re.compile(r"^[a-z0-9]{1,24}$")
ACK_PAIR = re.compile(r"^[A-Za-z0-9][^\s=]*=\S+$")
# Where this machine keeps things: never in an answer, at any depth, when the
# value is text or a list (a count under one of these names stays).
PATH_KEYS = frozenset(("cwd", "brief", "path", "paths", "checkout", "home", "tree", "trees", "worktree", "worktrees",
                       "merge_tree"))
# Values handed back exactly as they are (an ack, a session's title): never rewritten.
EXACT_KEYS = frozenset(("id", "key", "name", "session_id", "short_id"))
_LOCAL_PATH = re.compile(r"(?<![\w:/.~])~?/[^\s'\"`,;()<>\[\]{}]*/[^\s'\"`,;()<>\[\]{}]*")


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


def time_left(ctx):
    """Seconds before this watch must be done, or None outside a watch (a
    command run by hand). A watch pass sets `watch_until` to its own budget
    (failover.pass_deadline), then to the end of the listening between passes."""
    until = getattr(ctx, "watch_until", None)
    return None if until is None else until - time.monotonic()


def _net(ctx, ceiling=None):
    """How long one call to origin may take: `ceiling` (refs.NET_TIMEOUT_S when
    not given), and never past the time this watch has left."""
    ceiling = ceiling or refs.NET_TIMEOUT_S
    left = time_left(ctx)
    return ceiling if left is None else max(1, min(ceiling, int(left) - 5))


# --- the seal ---------------------------------------------------------------------

def key(ctx):
    """This project's sealing key on this machine, or None when the machine
    holds no chat channel secret."""
    try:
        shared = ctx.chat.shared_key(ctx.chat_dir)
    except (OSError, RuntimeError):
        return None
    return seal.project_key(shared, ctx.slug) if shared else None


def no_key(ctx):
    return ("the chat channel's secret is missing on %s, and what machines send each other is sealed with it: "
            "run zuuba up there" % ctx.name)


def _unseal(k, ref, doc):
    """(data, opened): an absent ref opens as empty."""
    if doc is None:
        return {}, True
    try:
        return seal.unseal(k, ref, doc), True
    except seal.Unopened:
        return {}, False


def read_orders(ctx, k, machine):
    """(sha, data, opened) of one machine's orders ref. Raises RuntimeError."""
    sha, doc = refs.read_orders(ctx.checkout, ref_name(machine), _net(ctx))
    return (sha,) + _unseal(k, refs.ORDERS_PREFIX + ref_name(machine), doc)


def read_results(ctx, k, machine):
    """(sha, data, opened) of one machine's results ref. Raises RuntimeError."""
    sha, doc = refs.read_results(ctx.checkout, ref_name(machine), _net(ctx))
    return (sha,) + _unseal(k, refs.RESULTS_PREFIX + ref_name(machine), doc)


def _write_orders(ctx, k, machine, expected, data):
    return refs.write_orders(ctx.checkout, ref_name(machine), expected,
                             seal.seal(k, refs.ORDERS_PREFIX + ref_name(machine), data), _net(ctx))


def _write_results(ctx, k, machine, expected, data):
    return refs.write_results(ctx.checkout, ref_name(machine), expected,
                              seal.seal(k, refs.RESULTS_PREFIX + ref_name(machine), data), _net(ctx))


def holds_lease(ctx, lease):
    """Is this install the one the lease names? Only it may give orders."""
    mine = ctx.state().get("install_id")
    return bool(lease) and lease.get("holder") == ctx.name and bool(mine) and lease.get("holder_install") == mine


def find_result(data, oid):
    for row in (data or {}).get("results") or []:
        if isinstance(row, dict) and row.get("id") == oid:
            return row
    return None


def _install_of(ctx, machine):
    """The install that checked in as `machine` most recently, within the takeover time."""
    now, best = now_utc(), None
    for row in refs.fetch_checkins(ctx.checkout, _net(ctx)):
        age = _age_s(row.get("at"), now)
        if row.get("host") == machine and age < ctx.stale_s and (best is None or age < best[0]):
            best = (age, row.get("install_id"))
    return best[1] if best else None


# --- the machine in charge: posting, and reading the answer ---------------------------

class MaybeSent(RuntimeError):
    """The order's push gave no answer origin could confirm: it may have been
    taken. `oid` is its id, for reading its answer later."""

    def __init__(self, machine, oid, error):
        super().__init__("the order %s for %s may have been sent: the code host did not confirm it (%s); zuuba remote "
                         "%s result %s says whether it was" % (oid, machine, error, machine, oid))
        self.machine, self.oid = machine, oid


def post(ctx, machine, op, args):
    """Post one order for `machine`: {"ok": True, "id"} or {"ok": False,
    "error"}. Raises MaybeSent when the push may have landed unconfirmed, and
    RuntimeError, when nothing was sent, if origin can't be reached."""
    if op not in OPS:
        return {"ok": False, "error": "%s is not an order a machine takes (%s)" % (op, ", ".join(OPS))}
    left = time_left(ctx)
    if left is not None and left < MIN_ORDER_S:
        # Every call to origin would get too little time: a push cut short may still land.
        return {"ok": False, "error": "this machine's watcher is about to start its next pass, so there is no time to "
                                      "send it now: send it again in a minute"}
    k = key(ctx)
    if not k:
        return {"ok": False, "error": no_key(ctx)}
    _, lease = refs.read(ctx.checkout, refs.LEASE, _net(ctx))
    if not holds_lease(ctx, lease):
        return {"ok": False, "error": "only the machine running Zuuba gives orders to another machine, and %s does "
                                      "not (the lease is with %s)" % (ctx.name, (lease or {}).get("holder") or "nobody")}
    to_install = _install_of(ctx, machine)
    if not to_install:
        return {"ok": False, "error": "%s has not checked in within %d min under an install of its own, so nothing "
                                      "there would take the order (its watcher is not running, or runs an older "
                                      "Zuuba: zuuba up there)" % (machine, ctx.stale_s // 60)}
    now = now_utc()
    order = {"id": "o" + secrets.token_hex(4), "op": op, "args": args, "from": ctx.name,
             "install": lease["holder_install"], "term": lease.get("term"), "at": now.isoformat(),
             "to": machine, "to_install": to_install}
    if len(json.dumps(order).encode("utf-8")) > MAX_BRIEF + MAX_TEXT:
        return {"ok": False, "error": "the order is too large to send to another machine"}
    try:
        tried_ssh, direct = order_ssh.send(ctx, k, order)
    except order_ssh.SSHRejected as error:
        return {"ok": False, "error": str(error), "id": order["id"]}
    if direct is not None:
        return {"ok": True, "id": order["id"], "machine": machine, "op": op, "result": direct}
    try:
        posted = _post_git(ctx, k, order, now)
    except RuntimeError as error:
        if tried_ssh and not isinstance(error, MaybeSent):
            raise MaybeSent(machine, order["id"], str(error)) from error
        raise
    if tried_ssh and not posted["ok"]:
        raise MaybeSent(machine, order["id"], posted["error"])
    return posted


def _post_git(ctx, k, order, now):
    machine, op = order["to"], order["op"]
    for _attempt in range(5):
        sha, data, _opened = read_orders(ctx, k, machine)   # one that does not open is replaced
        waiting = [o for o in data.get("orders") or [] if isinstance(o, dict) and _age_s(o.get("at"), now) < EXPIRY_S]
        if len(waiting) >= MAX_ORDERS:
            return {"ok": False, "error": "%d orders already wait on %s and none has been taken: its watcher is not "
                                          "running (zuuba up there starts it)" % (len(waiting), machine)}
        try:
            took = _write_orders(ctx, k, machine, sha, {"orders": waiting + [order]})
        except refs.Unconfirmed as error:
            raise MaybeSent(machine, order["id"], error)
        if took:
            return {"ok": True, "id": order["id"], "machine": machine, "op": op}
    return {"ok": False, "error": "the orders for %s kept changing while posting; try again" % machine}


def wait_result(ctx, machine, oid, wait_s):
    """The answer to order `oid` once `machine` posts it, looking every POLL_S
    seconds for up to `wait_s` (never past the time this watch has left);
    None when it has not come by then."""
    k = key(ctx)
    left = time_left(ctx)
    if left is not None:
        wait_s = min(wait_s, left - 5)
    if not k or wait_s <= 0:
        return None
    ref = refs.RESULTS_PREFIX + ref_name(machine)
    deadline = time.monotonic() + wait_s
    seen = None
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        time.sleep(min(POLL_S, remaining))
        try:
            sha = refs.peek(ctx.checkout, ref, _net(ctx, refs.PEEK_TIMEOUT_S))
            if sha and sha != seen:
                seen = sha
                hit = find_result(read_results(ctx, k, machine)[1], oid)
                if hit:
                    return hit
        except RuntimeError:
            continue   # origin did not answer this time: look again


def _unreadable(ctx, machine):
    return ("what %s posted does not open with this project's key (sealed with another chat channel secret, or "
            "not by Zuuba): it was left alone" % machine)


def result_of(ctx, machine, oid):
    """An answer posted earlier, or why there is none."""
    k = key(ctx)
    if not k:
        return {"ok": False, "id": oid, "machine": machine, "error": no_key(ctx)}
    _, data, opened = read_results(ctx, k, machine)
    hit = find_result(data, oid)
    if hit:
        return dict(hit, machine=machine)
    _, waiting, _opened = read_orders(ctx, k, machine)
    if any(isinstance(o, dict) and o.get("id") == oid for o in waiting.get("orders") or []):
        return {"ok": True, "queued": True, "id": oid, "machine": machine, "note": "%s has not taken it yet" % machine}
    if not opened:
        return {"ok": False, "id": oid, "machine": machine, "error": _unreadable(ctx, machine)}
    return {"ok": False, "id": oid, "machine": machine,
            "error": "no answer for %s on %s: answers are kept for its last %d orders, and an order not taken within "
                     "%d min is dropped" % (oid, machine, MAX_RESULTS, EXPIRY_S // 60)}


def cached_pending(ctx, machine, checked_in_s):
    """What waits on `machine` as its watcher last posted it, with no order sent."""
    found = {"ok": True, "machine": machine, "cached": True, "checked_in_s": checked_in_s}
    k = key(ctx)
    if not k:
        return dict(found, ok=False, error=no_key(ctx))
    _, data, opened = read_results(ctx, k, machine)
    if not opened:
        return dict(found, ok=False, error=_unreadable(ctx, machine))
    snap = data.get("pending")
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
    k = key(ctx)
    if not k:
        return ["The answers other machines sent back cannot be read here: " + no_key(ctx) + "."]
    now, lines, keep, posted = now_utc(), [], {}, {}
    for oid, rec in sent.items():
        if not isinstance(rec, dict) or _age_s(rec.get("at"), now) >= KEEP_S:
            continue
        machine = str(rec.get("machine"))
        if machine not in posted:
            try:
                posted[machine] = (read_results(ctx, k, machine)[1], read_orders(ctx, k, machine)[1])
            except RuntimeError:
                posted[machine] = None
        hit = find_result(posted[machine][0], oid) if posted[machine] else None
        waiting = posted[machine] and any(isinstance(o, dict) and o.get("id") == oid
                                          for o in posted[machine][1].get("orders") or [])
        # Past this age the order is refused wherever it is taken, whatever the two clocks say.
        expired = posted[machine] and _age_s(rec.get("at"), now) >= EXPIRY_S + FUTURE_S
        if hit:
            lines.append(describe_control(machine, hit))
        elif expired and waiting:
            lines.append('%s has not taken it: its watcher is not running, so your %s for "%s" was not done there.'
                         % (machine, rec.get("action"), rec.get("title")))
        elif expired:
            lines.append('%s never answered your %s for "%s": no answer was found, so check that session there.'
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
        return ("no machine holds the lease under an install of its own yet (right after a handoff): send it again "
                "once the machine running Zuuba has renewed the lease")
    if (order.get("from"), order.get("term")) != (lease.get("holder"), lease.get("term")):
        return ("it came from %s (term %s), which does not run Zuuba now (%s does, term %s): the machine running "
                "Zuuba may send it again" % (order.get("from"), order.get("term"), lease.get("holder"), lease.get("term")))
    if order.get("install") != lease.get("holder_install"):
        return "it came from an install of %s other than the one that holds the lease" % order.get("from")
    if lease.get("paused"):
        return "Zuuba is paused"
    age = _age_s(order.get("at"), now)
    if age >= EXPIRY_S or age < -FUTURE_S:
        return ("it was posted at %s; an order is taken within %d min or not at all: send it again if it is still "
                "wanted" % (order.get("at"), EXPIRY_S // 60))
    return None


def _book(ctx):
    """This machine's record of the orders it has taken, by id, of the last
    snapshot of waiting sessions it posted, and of the last document it could not open."""
    book = read_json(ctx.path("orders.json"))
    now = now_utc()
    done = {oid: rec for oid, rec in (book.get("done") or {}).items()
            if isinstance(rec, dict) and _age_s(rec.get("at"), now) < KEEP_S}
    return {"done": done, "pending_digest": book.get("pending_digest"), "unopened": book.get("unopened")}


def _save_book(ctx, book):
    _private_write(ctx.path("orders.json"), book)


def _left_unopened(ctx, ref, sha):
    """Log a document that does not open, once for each one."""
    book = _book(ctx)
    if book.get("unopened") == sha:
        return
    import failover   # it imports this module: imported here, not at the top

    failover.log_watch(ctx, {"at": now_utc().isoformat(), "unopened": ref, "sha": sha,
                             "note": "left alone: it is not sealed with this project's key"})
    book["unopened"] = sha
    _save_book(ctx, book)


def _engine(ctx, *argv):
    """Run one engine command here, as the watcher's own subprocess: its JSON
    answer. It runs for at most ENGINE_TIMEOUT_S, and never past the time the
    watch has left: its pass's budget, or the listening between passes."""
    timeout = ENGINE_TIMEOUT_S
    left = time_left(ctx)
    if left is not None:
        timeout = max(1, min(timeout, int(left) - 5))
    try:
        p = subprocess.run([sys.executable, ENGINE, "--checkout", ctx.checkout] + list(argv), cwd=ctx.checkout,
                           env=dict(os.environ, ZUUBA_HOME=ctx.home), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "zuuba %s gave no answer within %d s" % (argv[0], timeout)}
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
        if op in ("resume", "resume-session"):
            name = _worker(ctx, args.get("name"))
            argv = ["resume", name, "--message=" + _text(args.get("message"), MAX_TEXT, "the message")]
            if op == "resume-session":
                expected = _text(args.get("session_id"), 256, "the expected session ID")
                argv.append("--expect-session=" + expected)
            return _engine(ctx, *argv)
        if op == "stop":
            return _engine(ctx, "stop", _worker(ctx, args.get("name")))
        if op == "desktop":
            return _desktop(ctx, args)
    except ValueError as error:
        return {"ok": False, "error": str(error)}
    return {"ok": False, "error": "%r is not an order a machine takes" % (op,)}


def _scrub(text):
    """A local path in text, cut to its last part: `/Users/me/repo/app.py` becomes `.../app.py`."""
    return _LOCAL_PATH.sub(lambda m: ".../" + m.group(0).rstrip("/").rsplit("/", 1)[-1], text)


def _no_paths(value, key=None):
    """An answer without this machine's local paths in it, at any depth."""
    if isinstance(value, dict):
        return {k: _no_paths(v, k) for k, v in value.items()
                if not (k in PATH_KEYS and isinstance(v, (str, list)))}
    if isinstance(value, list):
        return [_no_paths(v, key) for v in value]
    if isinstance(value, str) and key not in EXACT_KEYS:
        return _scrub(value)
    return value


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


def _publish(ctx, k, me, new, pending=None):
    """Post answers (and a snapshot of what waits here) on this machine's results ref."""
    ids = {row["id"] for row in new}
    for _attempt in range(5):
        sha, data, _opened = read_results(ctx, k, me)   # one that does not open is replaced
        old = [row for row in data.get("results") or [] if isinstance(row, dict)]
        if pending is None and all(row in old for row in new):
            return True   # already there: an earlier pass posted them
        value = {"results": ([row for row in old if row.get("id") not in ids] + new)[-MAX_RESULTS:]}
        snap = pending if pending is not None else data.get("pending")
        if snap is not None:
            value["pending"] = snap
        if _write_results(ctx, k, me, sha, value):
            return True
    return False


def _remove(ctx, k, me, ids):
    """Take the orders answered (and anything that is not an order) off this machine's orders ref."""
    for _attempt in range(5):
        sha, data, opened = read_orders(ctx, k, me)
        orders = data.get("orders") or []
        kept = [o for o in orders if isinstance(o, dict) and isinstance(o.get("id"), str) and o["id"] not in ids]
        if opened and len(kept) == len(orders):
            return True
        if _write_orders(ctx, k, me, sha, {"orders": kept}):
            return True
    return False


def _summary(results):
    return [{"id": r["id"], "op": r.get("op"), "ok": r.get("ok"), **({"refused": True} if r.get("refused") else {})}
            for r in results]


def _execute(ctx, order):
    try:
        return execute(ctx, order)
    except Exception as error:   # whatever went wrong is this order's answer, never the end of the watch pass
        return {"ok": False, "error": "%s failed on %s: %s" % (order.get("op"), ctx.name, error)}


def service(ctx, lease=None):
    """Carry out the orders waiting for this machine, each at most once, and
    post their answers. `lease` is the one this pass read (read here when
    None). Returns {"ok", "taken": [{"id", "op", "ok"}]}; never raises."""
    try:
        return _service(ctx, lease)
    except Exception as error:   # it runs inside the watch pass: nothing in it may stop the pass
        return {"ok": False, "error": _scrub(str(error))[:200]}


def _take(ctx, order, lease, now, book):
    """Execute once under the watch lock, shared by SSH and Git delivery."""
    done = book["done"]
    oid = order["id"]
    rec = done.get(oid)
    if rec is None:
        why = refusal(order, lease, now)
        if why:
            result = _result(order, {"ok": False, "error": "refused: " + why}, refused=why)
        else:
            left = time_left(ctx)
            if left is not None and left < MIN_ORDER_S:
                return None  # the next watch pass takes it
            done[oid] = {"at": now.isoformat(), "result": None}
            _save_book(ctx, book)   # before it runs: a watcher stopped mid-way never runs it again
            result = _result(order, _execute(ctx, order))
        done[oid] = {"at": now.isoformat(), "result": result}
        _save_book(ctx, book)
    elif rec.get("result") is None:
        result = _result(order, {"ok": False, "error": "%s stopped while carrying this out, so it may be half "
                                                       "done: check before ordering it again" % ctx.name})
        rec["result"] = result
        _save_book(ctx, book)
    else:
        result = rec["result"]
    return result


def _service(ctx, lease):
    me = ref_name(ctx.name)
    k = key(ctx)
    if not k:
        if refs.peek(ctx.checkout, refs.ORDERS_PREFIX + me, _net(ctx, refs.PEEK_TIMEOUT_S)) is None:
            return {"ok": True, "taken": []}
        return {"ok": False, "error": no_key(ctx)}
    sha, data, opened = read_orders(ctx, k, me)
    if not opened:
        _left_unopened(ctx, refs.ORDERS_PREFIX + me, sha)
        return {"ok": True, "taken": [], "unopened": True}
    orders = data.get("orders") or []
    if not orders:
        return {"ok": True, "taken": []}
    if lease is None:
        _, lease = refs.read(ctx.checkout, refs.LEASE, _net(ctx))
    mine = ctx.state().get("install_id")
    now = now_utc()
    book = _book(ctx)
    results, answered, deferred = [], set(), False
    for order in orders:
        if not isinstance(order, dict) or not isinstance(order.get("id"), str):
            continue   # nothing to answer it by: taken off the ref below
        if not mine or order.get("to_install") != mine:
            continue   # for another install under this machine's name: left for it
        oid = order["id"]
        result = _take(ctx, order, lease, now, book)
        if result is None:
            deferred = True
            continue
        answered.add(oid)
        results.append(result)
    found = {"ok": True, "taken": _summary(results)}
    if deferred:
        found["deferred"] = True
    if results and not _publish(ctx, k, me, results):
        return dict(found, ok=False, error="could not post the answers; the next pass posts them")
    if answered:
        _remove(ctx, k, me, answered)
    return found


def _snapshot_answer(answer):
    """Advertise a worker exchange without putting its contents in every check-in."""
    waiting = []
    for row in answer.get("waiting", []):
        ask = row.get("ask") or {}
        if (row.get("worker") and ask.get("kind") == "finished"
                and workers.is_worker_exchange(ask.get("text"))):
            row = dict(row, ask=dict(ask, worker_exchange=True, text="Worker question or reply ready to fetch."))
        waiting.append(row)
    return dict(answer, waiting=waiting)


def publish_pending(ctx):
    """Post what waits on this machine (`pending --peek`: marks nothing seen)
    when it differs from what was posted last. Says what it did."""
    k = key(ctx)
    if not k:
        return "no key"
    answer = _engine(ctx, "pending", "--peek")
    if not answer.get("ok"):
        return "unavailable"
    snap = fit(_snapshot_answer(answer), MAX_SNAPSHOT)
    digest = hashlib.sha1(json.dumps(snap, sort_keys=True).encode("utf-8")).hexdigest()
    book = _book(ctx)
    if book.get("pending_digest") == digest:
        return "unchanged"
    if not _publish(ctx, k, ref_name(ctx.name), [], pending=dict(snap, at=now_utc().isoformat())):
        return "not posted"
    book = _book(ctx)
    book["pending_digest"] = digest
    _save_book(ctx, book)
    return "posted"


def stand_by(ctx, lease):
    """A watch pass on a machine that stands by: carry out its orders, then
    post what waits here. The keys go into the watch's answer."""
    found = {"orders": service(ctx, lease)}
    try:
        found["pending_snapshot"] = publish_pending(ctx)
    except Exception:   # it runs inside the watch pass: nothing in it may stop the pass
        found["pending_snapshot"] = "unavailable"
    return found


class Listener:
    """A machine that stands by, between scheduled passes: one cheap look at
    its orders ref every LISTEN_S, outside the watch lock, and a pass of
    service() under the lock only when the ref has moved since the last pass
    that succeeded. It starts having seen nothing, so an order posted just
    after the watch's own pass is never taken for one already served."""

    def __init__(self, ctx):
        self.ctx, self.ref = ctx, refs.ORDERS_PREFIX + ref_name(ctx.name)
        self.sha = None
        self.next_at = time.monotonic() + LISTEN_S

    def moved(self):
        """Without the watch lock: the orders ref's commit when a look is due and
        it has moved since the last pass that succeeded, else None. Never raises."""
        if time.monotonic() < self.next_at:
            return None
        self.next_at = time.monotonic() + LISTEN_S
        try:
            sha = refs.peek(self.ctx.checkout, self.ref, _net(self.ctx, refs.PEEK_TIMEOUT_S))
        except RuntimeError:
            return None
        return sha if sha and sha != self.sha else None

    def serve(self, sha):
        """With the watch lock held: a pass of service(), and `sha` remembered
        only when it succeeded, so a failed pass is tried again at the next look."""
        done = service(self.ctx)
        if done.get("ok") and not done.get("deferred"):
            self.sha = sha
        return done


# --- `zuuba remote` ---------------------------------------------------------------

def _cli_args(ctx, args):
    """The order's arguments from the command line; bad usage exits 2."""
    op, words = args.op, list(args.args or [])

    def one(what):
        if len(words) != 1:
            fail("%s takes %s" % (op, what), 2)
        return words[0]

    def text(value, what):
        if len(value.encode("utf-8")) > MAX_TEXT:
            fail("%s is longer than the %d KB one order may carry" % (what, MAX_TEXT // 1024), 2)
        return value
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
    if op in ("resume", "resume-session"):
        name = one("the worker's name")
        if not args.message:
            fail("--message is what to tell it", 2)
        found = {"name": name, "message": text(args.message, "--message")}
        if op == "resume-session":
            if not args.expect_session or len(args.expect_session.encode("utf-8")) > 256:
                fail("resume-session takes --expect-session with the expected session ID", 2)
            found["session_id"] = args.expect_session
        return found
    if op == "stop":
        return {"name": one("the worker's name")}
    command = (" ".join(words) if words else sys.stdin.read()).strip()   # desktop: the owner's own message
    return {"text": text(command, "the session command")}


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
    result = posted.get("result") or wait_result(ctx, machine, posted["id"], args.wait)
    if result is None:
        out(ctx.answer({"ok": True, "queued": True, "id": posted["id"], "machine": machine, "op": args.op,
                        "note": "no answer within %d s: zuuba remote %s result %s reads it later"
                                % (args.wait, machine, posted["id"])}))
        return
    out(ctx.answer(dict(result, machine=machine)))
