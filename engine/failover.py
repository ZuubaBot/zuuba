"""failover: exactly one machine runs the manager.

Exactly one machine runs the manager (one reader of the chat channel, one
merger). Which one is decided by a LEASE: refs.LEASE on origin, holding
{"holder", "term", "renewed_at", "owner_chat_id"}. It moves only by
compare-and-swap, so two machines can never both win a takeover.

`watch` runs every few minutes on every machine from a background job (no AI
involved). On the holder it renews the lease and restarts the manager if it
died. On any other machine it carries out the manager's orders (orders.py) and
posts what waits there; when the lease has gone unrenewed for the profile's
takeover time it takes the lease, starts the manager there and tells the user.
A machine that finds the lease held elsewhere stops any manager of its own (a
machine waking from sleep after a takeover). Nothing
moves back on its own: `lease handoff --to <machine>` moves it, on the user's
word.

Every watch pass, holder and standby alike, also checks in on a ref of its
own (refs.CHECKIN_PREFIX): the lease stays the holder's alone, so its
compare-and-swap never races a standby. A handoff goes only to a machine that
checked in within the takeover time, so it names one whose watcher is alive
and will start the manager there.
"""

import datetime as dt
import fcntl
import json
import os
import re
import time
import uuid

import delegate
import refs
import manager_inbox
import orders
import providers
import session_inventory
import session_monitor
import workers
from base import session_message, env_int, fail, now_utc, out, read_json, sh, write_json
from capacity import live
from profilestore import ROOT


def lease_age_s(lease, now):
    try:
        when = dt.datetime.fromisoformat(str(lease.get("renewed_at")))
        return (now - when).total_seconds()
    except (ValueError, TypeError):  # unparseable, or a timestamp with no zone
        return float("inf")


def ref_safe(name):
    return re.sub(r"[^a-z0-9-]", "-", str(name).lower()) or "unnamed"


def checked_in(ctx, now, install_id):
    """The OTHER machines that checked in within the takeover time, newest
    first: [{"host", "age_s", "role"}]. A machine renamed since keeps its
    old-name check-in for a while; one install counts once, under its newest
    name, and this machine's own install never counts."""
    newest = {}
    for r in refs.fetch_checkins(ctx.checkout):
        age = lease_age_s({"renewed_at": r.get("at")}, now)
        if age >= ctx.stale_s or r.get("host") == ctx.name or (install_id and r.get("install_id") == install_id):
            continue
        key = r.get("install_id") or "host:" + str(r.get("host"))
        if key not in newest or age < newest[key]["age_s"]:
            newest[key] = {"host": r["host"], "age_s": round(age), "role": r.get("role")}
    return sorted(newest.values(), key=lambda h: h["age_s"])


def twin_checked_in(row, mine, last, now, stale_s):
    """Has another install checked in under this machine's name since this
    one last did under it? `row`: the check-in on that name; `last`: this
    install's last check-in, {"ref", "at"}, whatever its name was then (the
    caller passes only one made under this name, so a rename starts afresh).
    Both installs overwrite one check-in, so each sees the other's."""
    if not row or not mine or not (last or {}).get("at") or row.get("install_id") in (None, mine):
        return False
    theirs, ours = lease_age_s({"renewed_at": row.get("at")}, now), lease_age_s({"renewed_at": last["at"]}, now)
    return theirs < ours and theirs < stale_s


TWIN_TEXT = ("Two machines are both named %s, so Zuuba can't tell them apart. Give the second one a name of its own "
             "in the profile, then run install on it under that name.")


def twin_watch(ctx, cfg, rows, name, mine, twin_seen, lease, now):
    """Tell the owner once of two installs under one name, whichever sees it
    first, and say so in this machine's check-in ("twin_told"), so the other
    install, reading it, stays quiet. A name not seen twinned for the takeover
    time is told again if it happens again. Returns (notified or None, told)."""
    told = cfg.get("twin") if isinstance(cfg.get("twin"), dict) else {}
    if told.get("name") != name or lease_age_s({"renewed_at": told.get("seen_at")}, now) >= ctx.stale_s:
        told = {}
    notified = None
    if twin_seen:
        row = next((r for r in rows or [] if r.get("ref") == name), None)
        theirs = row if row and row.get("install_id") not in (None, mine) else {}
        if not told and not theirs.get("twin_told"):
            notified = notify(ctx, TWIN_TEXT % ctx.name, lease, kind="Blocked")
        told = {"name": name, "seen_at": now.isoformat()}
    cfg.pop("twin_notified", None)   # the flag before, which never let a second twin be told
    if told:
        cfg["twin"] = told
    else:
        cfg.pop("twin", None)
    return notified, bool(told)


def owner_id(ctx, lease):
    """Who the manager answers to on the chat channel: whoever this machine is
    paired with, else whoever the lease says (a machine that never paired)."""
    return ctx.chat.owner(ctx.chat_dir) or (lease or {}).get("owner_chat_id")


def notify(ctx, text, lease, kind="Status"):
    return ctx.chat.notify(session_message(kind, ctx.manager, text), owner_id(ctx, lease), ctx.chat_dir)


def decide(lease, me, role, manager_live, now, stale_s):
    """What `watch` does. Pure, so every branch is testable:
    renew | start+renew | take | stop | stand-by | wait | paused."""
    if not lease:
        return "take" if role == "main" else "wait"
    if lease.get("paused"):
        # The user stopped the manager: no machine starts it until `lease resume`.
        return "paused"
    if lease.get("holder") == me:
        return "renew" if manager_live else "start+renew"
    if lease_age_s(lease, now) >= stale_s:
        return "take"
    return "stop" if manager_live else "stand-by"


def log_watch(ctx, entry):
    path = ctx.path("watch.log")
    try:
        with open(path, "a") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
        if os.path.getsize(path) > 1_000_000:  # one line per pass: keep the recent half
            with open(path) as fh:
                lines = fh.readlines()
            with open(path, "w") as fh:
                fh.writelines(lines[len(lines) // 2:])
    except OSError:
        pass


def watch_lock(ctx, wait_s=0.0):
    """The per-machine watch lock (an open file holding it), or None if
    another watch or restart still holds it after `wait_s` seconds."""
    lock = open(ctx.path("watch.lock"), "w")
    deadline = time.monotonic() + wait_s
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return lock
        except OSError:
            if time.monotonic() >= deadline:
                lock.close()
                return None
            time.sleep(0.5)


ACTIVE_INBOX_STATUSES = (
    "waiting", "filtered", "dispatched", "working", "replied",
    "notice pending", "desktop reply pending", "delivery failed",
    "primary limited", "probe failed",
    "wake dispatched", "wake reported", "wake quiet", "wake held", "wake failed",
)
# The watch actions of a machine that does not hold the lease and stands by:
# it carries out the manager's orders.
STANDING_BY = ("stand-by", "stop")


PASS_MARGIN_S = 15   # a pass ends this long before the takeover time, counted from the next scheduled watch


def pass_deadline(ctx, started_at):
    """When a watch pass must be done, its orders and waits included: half the
    takeover time, so a stand-by's check-in never goes stale during one, and
    never so late that the holder's next renewal, a scheduled watch after the
    pass, comes past the takeover time."""
    watch_s = ctx.profile["machines"]["watch_minutes"] * 60
    return started_at + min(ctx.stale_s / 2, ctx.stale_s - watch_s - PASS_MARGIN_S)


def listen_deadline(ctx, started_at):
    """When listening between scheduled watches ends: well before the next one is due."""
    seconds = min(ctx.stale_s, ctx.profile["machines"]["watch_minutes"] * 60)
    return started_at + max(0, seconds - 40)


def listen_for_orders(ctx, deadline, listener):
    """A machine that stands by, until the next watch is due: the listener
    looks for new orders every few seconds without the watch lock, and takes
    the lock only to carry out what it found, so restart and pause stay
    available in between. It stops looking while there is still time to
    carry an order out before the deadline."""
    while True:
        left = deadline - time.monotonic() - orders.MIN_ORDER_S
        if left <= 0:
            return
        time.sleep(min(orders.LISTEN_S, max(0.1, left)))
        if deadline - time.monotonic() < orders.MIN_ORDER_S:
            return
        sha = listener.moved()
        if not sha:
            continue
        lock = watch_lock(ctx)
        if lock is None:
            return
        try:
            listener.serve(sha)
        finally:
            lock.close()


def cmd_watch(ctx, args):
    started_at = time.monotonic()
    # One watch at a time per machine (the background job and a person can
    # overlap), or two could each see "no manager" and start one.
    lock = watch_lock(ctx)
    if lock is None:
        result = {"ok": True, "action": "busy", "note": "another watch is running on this machine"}
        log_watch(ctx, dict(result, at=now_utc().isoformat()))
        out(ctx.answer(result))
        return
    # The pass has a budget of its own, however short the watch (pass_deadline).
    ctx.watch_until = pass_deadline(ctx, started_at)
    try:
        result = watch_once(ctx, args.dry_run)
        if result.get("inbox") == "restore primary":
            result["primary_recovery"] = watch_once(ctx)
        out(ctx.answer(result))
    finally:
        lock.close()
    # From here on, nothing this watch waits on (an order, another machine's answer) runs past the next one.
    ctx.watch_until = listen_deadline(ctx, started_at)
    # A machine that stands by keeps listening for orders until the next watch.
    listener = None
    if getattr(args, "listen", False) and not args.dry_run and result.get("action") in STANDING_BY:
        listener = orders.Listener(ctx)
    if getattr(args, "listen", False) and not args.dry_run and result.get("inbox") in ACTIVE_INBOX_STATUSES:
        # Yield the normal watch lock between deliveries so restart and pause
        # remain available. Finish cleanly before the next scheduled renewal.
        seconds = min(ctx.stale_s, ctx.profile["machines"]["watch_minutes"] * 60)
        deadline = started_at + max(0, seconds - 40)
        last_monitor = time.monotonic()
        while time.monotonic() < deadline:
            time.sleep(3)
            if time.monotonic() >= deadline:
                return
            lock = watch_lock(ctx)
            if lock is None:
                return
            try:
                # Nothing to do reads the lease from origin at most every
                # LEASE_CACHE_S; anything that may change something reads it fresh.
                status = service_inbox(ctx, manager_inbox.LEASE_CACHE_S)
                if status in ("inactive", "stale lease", "restore primary", "pairing changed", "unavailable",
                              "lease moved"):
                    if status in ("inactive", "stale lease", "lease moved"):
                        manager_inbox.stop_turns(ctx)
                    if status == "restore primary":
                        watch_once(ctx)
                    return
                if status in ACTIVE_INBOX_STATUSES and time.monotonic() - last_monitor >= 60:
                    last_monitor = time.monotonic()
                    monitor_sessions(ctx, None)
            finally:
                lock.close()
    elif getattr(args, "listen", False) and not args.dry_run and delegate.has_open_escalations(ctx):
        seconds = min(ctx.stale_s, ctx.profile["machines"]["watch_minutes"] * 60)
        deadline = started_at + max(0, seconds - 40)
        while time.monotonic() < deadline and delegate.has_open_escalations(ctx):
            time.sleep(min(10.0, max(0.5, deadline - time.monotonic())))
            if time.monotonic() >= deadline:
                return
            due = listener.moved() if listener else None   # orders keep arriving while replies are awaited
            lock = watch_lock(ctx)
            if lock is None:
                return
            try:
                if due:
                    listener.serve(due)
                delegate.service_remote_inbox(ctx)
            except (OSError, RuntimeError):
                pass
            finally:
                lock.close()
    if listener:
        listen_for_orders(ctx, listen_deadline(ctx, started_at), listener)


def service_inbox(ctx, lease_max_age=0):
    try:
        return manager_inbox.service(ctx, lease_max_age)
    except (OSError, RuntimeError) as error:
        log_watch(ctx, {"at": now_utc().isoformat(), "inbox_error": str(error)[:200]})
        return "unavailable"


def monitor_sessions(ctx, expected_owner):
    try:
        paired = ctx.chat.inbox_owner(ctx.chat_dir)
        if not paired or (expected_owner and paired != expected_owner):
            return None
        return session_monitor.check(ctx, paired)
    except (OSError, RuntimeError) as error:
        log_watch(ctx, {"at": now_utc().isoformat(), "monitor_error": str(error)[:200]})
        return None


def watch_once(ctx, dry_run=False):
    """One watch pass; returns the result (logged here, printed by the caller)."""
    me, role, root, stale_s = ctx.name, ctx.role, ctx.checkout, ctx.stale_s
    cfg = ctx.state()
    now = now_utc()
    takeover_min = stale_s // 60
    try:
        sha, lease = refs.read(root, refs.LEASE)
    except RuntimeError as e:
        # Can't see the lease. If this machine was the holder and hasn't
        # confirmed it for a full takeover time, another machine may have taken
        # over by now: fence ourselves (stop the manager here) rather than risk
        # two. The chat channel needs no code host, so the user is told.
        result = {"ok": False, "machine": me, "action": "none", "error": str(e)}
        last_ok = cfg.get("last_lease_ok")
        ticket = read_json(ctx.path("manager-inbox-active.json"))
        last_owner_check = last_ok if cfg.get("last_holder_me") else ticket.get("lease_renewed_at")
        if ticket and lease_age_s({"renewed_at": last_owner_check}, now) >= stale_s and not dry_run:
            result["inbox_fenced"] = manager_inbox.stop_turns(ctx)
        if cfg.get("last_holder_me") and last_ok and lease_age_s({"renewed_at": last_ok}, now) >= stale_s:
            if not dry_run and workers.live_session(ctx, ctx.manager):
                workers.stop_manager(ctx)
                result.update(action="fenced", notified=notify(
                    ctx, "Zuuba stopped on %s: this machine couldn't reach the code host for %d min, so another "
                         "machine may be running Zuuba now." % (me, int(lease_age_s({"renewed_at": last_ok}, now) // 60)),
                    None, kind="Stopped"))
        log_watch(ctx, dict(result, at=now.isoformat()))
        return result
    if not dry_run:
        # The main branch too, so a change to the profile reaches this machine
        # within one pass; then no sleep on mains power until the next pass, so
        # the holder keeps renewing and a standby can take over.
        sh(["git", "-C", root, "fetch", "-q", "--no-tags", "origin", ctx.main], check=False)
        ctx.mach.keep_awake(seconds=ctx.profile["machines"]["watch_minutes"] * 60 + 120)
    manager = workers.live_session(ctx, ctx.manager)
    inbox = (lease or {}).get("manager_inbox")
    local_inbox = inbox and lease.get("holder") == me
    action = decide(lease, me, role, bool(manager or local_inbox), now, stale_s)
    mine = cfg.get("install_id")
    if (lease and lease.get("holder") == me and lease.get("holder_install") and mine
            and lease["holder_install"] != mine and action in ("renew", "start+renew")):
        # The lease names this machine but another install holds it: a second
        # machine with the same name. Never renew or start on its behalf.
        action = "twin"
    result = {"ok": True, "machine": me, "role": role, "action": action,
              "holder": (lease or {}).get("holder"), "term": (lease or {}).get("term")}
    owner = owner_id(ctx, lease)
    base = {"owner_chat_id": owner} if owner else {}
    holder_me = False
    lease_confirmed = True   # False when this pass could not confirm what the lease holds
    tell_backup = False   # a backup outage began this pass and the owner has not been told of it
    max_fail = env_int("ZUUBA_START_FAILURES", 3)
    if action in ("renew", "start+renew"):
        holder_me = True
        if not dry_run and not inbox and manager_inbox.configured(ctx):
            last = manager or workers.load_registry(ctx).get(ctx.manager)
            if last and last.get("session_id") != lease.get("last_manager_limit"):
                inbox = manager_inbox.activation(ctx, last, owner)
                if inbox:
                    inbox["exhausted_session"] = last["session_id"]
        if action == "start+renew" and not dry_run and not inbox:
            # Start BEFORE renewing: a machine that can't run the manager must
            # let the lease lapse so another takes over, not hold it forever.
            ctx.chat.ensure_access(owner, ctx.chat_dir)
            started = workers.start_manager(ctx)
            result["start"] = started
            if not started.get("ok"):
                inbox = manager_inbox.activation(ctx, None, owner, started.get("error"))
            if not (started.get("ok") or started.get("already_running") or inbox):
                fails = int(cfg.get("start_failures") or 0) + 1
                cfg["start_failures"] = fails
                result["start_failures"] = fails
                if fails >= max_fail:
                    result.update(action="lapse", note="the manager failed to start %d times; letting the lease lapse" % fails)
                    if fails == max_fail:
                        result["notified"] = notify(
                            ctx, "Zuuba can't start on %s (%s). Letting another machine take over within %d min."
                                 % (me, (started.get("error") or "unknown error")[:120], takeover_min), lease, kind="Blocked")
            else:
                cfg["start_failures"] = 0
        if result["action"] != "lapse":
            fresh = dict(lease, renewed_at=now.isoformat(), **base)
            if inbox:
                fresh["manager_inbox"] = inbox
                if not lease.get("manager_inbox"):
                    fresh["manager_outage"], tell_backup = manager_inbox.begin_outage(lease, now)
            if mine:
                fresh["holder_install"] = mine
            try:
                renewed = refs.write(root, refs.LEASE, sha, fresh)
            except refs.Unconfirmed as e:
                # It may have won: this machine stays the holder for the offline fence, but this pass is
                # no confirmed look at the lease, so the fence's clock keeps the last one that was.
                renewed, lease_confirmed = True, False
                result.update(ok=False, error="the renewal may not have reached the code host (%s); the next watch "
                                              "reads the lease again" % e)
            if not renewed:
                result.update(action="lost", note="the lease moved while renewing; the next watch reads it again")
                holder_me = False
            else:
                result["relay"] = "unchanged" if dry_run else workers.ensure_relay(ctx, want=False)
    elif action == "take":
        prev = (lease or {}).get("holder")
        claim = dict({"holder": me, "term": int((lease or {}).get("term") or 0) + 1, "holder_install": mine,
                      "renewed_at": now.isoformat(), "taken_from": prev}, **base)
        if inbox:
            claim["manager_inbox"] = inbox
        if (lease or {}).get("manager_outage"):
            claim["manager_outage"] = lease["manager_outage"]
        if refs.write(root, refs.LEASE, sha, claim):
            holder_me = True
            result.update(term=claim["term"], holder=me)
            if not dry_run:
                result["relay"] = workers.ensure_relay(ctx, want=False)
                ctx.chat.ensure_access(claim.get("owner_chat_id"), ctx.chat_dir)
                if not inbox:
                    started = workers.start_manager(ctx)
                    result["start"] = started
                    if not started.get("ok"):
                        inbox = manager_inbox.activation(ctx, None, owner, started.get("error"))
                        if inbox:
                            current_sha, current = refs.read(root, refs.LEASE)
                            outage, tell = manager_inbox.begin_outage(claim, now)
                            if current != claim or not refs.write(root, refs.LEASE, current_sha,
                                                                  dict(claim, manager_inbox=inbox, manager_outage=outage)):
                                inbox = None
                                holder_me = False
                                result["action"] = "lost"
                            else:
                                tell_backup = tell
                cfg["start_failures"] = 0
                if prev:
                    result["notified"] = notify(
                        ctx, "Zuuba moved to %s: %s stopped checking in %d min ago. Reply \"move to %s\" to move "
                             "it back once that machine is up." % (me, prev, int(lease_age_s(lease, now) // 60), prev),
                        claim)
        else:
            result.update(action="lost", note="another machine took the lease first")
    elif action == "stop":
        result["stopped"] = False if dry_run else workers.stop_manager(ctx)
        result["relay"] = "unchanged" if dry_run else workers.ensure_relay(ctx, want=False)
    elif action == "stand-by":
        # No session passes messages here any more (orders below): one left over is stopped.
        result["relay"] = "unchanged" if dry_run else workers.ensure_relay(ctx, want=False)
    elif action == "paused" and not dry_run:
        result["stopped"] = workers.stop_manager(ctx)
        result["relay"] = workers.ensure_relay(ctx, want=False)
    elif action == "twin" and not dry_run:
        result["stopped"] = workers.stop_manager(ctx)
    if not dry_run and action in STANDING_BY:
        # The machine in charge reaches this one through orders on the code
        # host, carried out here by the watcher itself.
        result.update(orders.stand_by(ctx, lease))
    if not dry_run and holder_me and inbox:
        status = service_inbox(ctx)
        result["inbox"] = status
        if tell_backup:
            # When an outage starts, and again on a relapse (`begin_outage`): the native reader may have taken a message.
            notify(ctx, "The primary manager reached its usage limit. Zuuba is switching this chat to a backup. "
                        "If your last message went unanswered, please send it again.", lease)
        if status in ACTIVE_INBOX_STATUSES:
            mon = monitor_sessions(ctx, inbox.get("owner") if isinstance(inbox, dict) else owner)
            if mon:
                result["monitor"] = mon
    if not dry_run and not holder_me and not manager_inbox.stop_turns(ctx):
        result["inbox_fence_pending"] = True
    # A profile on the main branch that was refused: the holder tells the user
    # once per problem, since nothing else would.
    if holder_me and not dry_run and ctx.profile_problem != cfg.get("profile_problem_told"):
        if ctx.profile_problem:
            notify(ctx, "Zuuba: " + ctx.profile_problem[:300] + " The last valid profile stays in force.", lease)
        cfg["profile_problem_told"] = ctx.profile_problem
    if not dry_run:
        # Refresh local delegation and provider mirrors (hooks read only these)
        # and consume any cross-machine owner replies.
        try:
            delegate.sync_state(ctx)
            providers.load_state(ctx)
            delivered = delegate.service_remote_inbox(ctx)
            if delivered:
                result["replies_delivered"] = delivered
            undelivered = delegate.check_sent_replies(ctx)
            if undelivered:
                result["replies_undelivered"] = undelivered
        except (OSError, RuntimeError):
            pass
    # Every machine whose watcher runs checks in, so a handoff can only name a
    # machine that will start the manager (a standby too: it is the usual target).
    # Include compact read-only session metadata so the active manager sees open
    # project sessions across checked-in machines without sharing transcripts.
    checkin_data = {"host": me, "at": now.isoformat(), "role": role, "install_id": mine}
    if not dry_run:
        try:
            checkin_data.update(session_inventory.checkin_payload(ctx))
        except (OSError, RuntimeError):
            checkin_data["sessions_unavailable"] = [{"provider": "all", "source": "inventory"}]
    # A dry run changes nothing anywhere, this machine's check-in included.
    result["checked_in"] = False
    if not dry_run:
        name = ref_safe(me)
        try:
            rows = refs.fetch_checkins(root)
        except RuntimeError:
            rows = None
        last = cfg.get("last_checkin") if isinstance(cfg.get("last_checkin"), dict) else {}
        row = next((r for r in rows or [] if r.get("ref") == name), None)
        # A machine that stands by under this name too, which the lease never shows.
        seen = rows is not None and twin_checked_in(row, mine, last if last.get("ref") == name else None, now, stale_s)
        if seen:
            result["twin"] = True
        notified, told = twin_watch(ctx, cfg, rows, name, mine, seen or action == "twin", lease, now)
        if notified is not None:
            result["notified"] = notified
        if told:
            checkin_data["twin_told"] = True
        # Stamped as it is pushed, not when the pass began: a long pass must not age it. No test pins
        # this: the tests' clock (ZUUBA_TEST_NOW) is fixed for a whole pass, so both stamps are equal.
        checkin_data["at"] = now_utc().isoformat()
        result["checked_in"] = rows is not None and refs.check_in(root, name, checkin_data, rows)
        if result["checked_in"]:
            cfg["last_checkin"] = {"ref": name, "at": checkin_data["at"]}
        cfg.pop("last_checkin_at", None)
    # What this machine last confirmed, for the offline fence above.
    cfg["last_holder_me"] = holder_me
    if lease_confirmed:
        cfg["last_lease_ok"] = now.isoformat()
    if not dry_run:
        ctx.save_state(cfg)
    log_watch(ctx, dict(result, at=now.isoformat()))
    return result


# --- restart: what a person runs to get a fresh session -----------------------------
#
# A restart must always end with a fresh session on the playbooks just updated,
# so it stops whatever Zuuba session this machine runs (the manager, or a relay
# left from before orders), waits until the list no longer shows it, then runs
# one watch pass, which starts exactly what this machine should run, the way the
# watcher always does: the manager with its chat channel if this machine holds
# the lease (renewing it, so no other machine sees it stale), else nothing, since
# a machine that stands by runs no session: its watcher carries out the orders.
# All of it under the watch lock, so a background watch in the gap can't see
# "no manager" and start a second reader of the chat channel.

def label(ctx, name):
    return "Zuuba" if name == ctx.manager else "Zuuba relay"


def joined(ctx, rows):
    return " and ".join("%s %s" % (label(ctx, s["name"]), workers.short_id(s)) for s in rows)


def running_here(ctx):
    """The Zuuba sessions this machine runs now: the manager, a leftover relay, or both."""
    names = (ctx.manager, ctx.relay())
    return [s for s in ctx.ai.sessions() if s["name"] in names and live(s)]


def restart_plan(ctx):
    """What a restart would do, changing nothing."""
    old = running_here(ctx)
    msg = ("Would stop %s and start a fresh one" % joined(ctx, old)) if old else "No Zuuba is running; would start one"
    return {"ok": True, "dry_run": True, "machine": ctx.name, "message": msg,
            "would_stop": [{"name": s["name"], "id": workers.short_id(s)} for s in old]}


def restart(ctx):
    """Replace whatever Zuuba session this machine runs with a fresh one,
    never two: the answer, with "restarted" and one line in "message". "ok"
    is False when a session should be running here now and is not. Raises
    RuntimeError when the running Zuuba was left alone."""
    # As the background watch does: a fresh session can take seconds to be
    # listed, and one never listed is stopped again as unlisted.
    os.environ.setdefault("ZUUBA_SID_TRIES", "30")
    lock = watch_lock(ctx, float(env_int("ZUUBA_LOCK_WAIT_S", 120)))
    if lock is None:
        raise RuntimeError("a watch is running on this machine and still holds its lock; left the running Zuuba "
                           "alone, try again in a minute")
    try:
        # Stopping the manager while blind to the lease could leave none
        # anywhere (the watch pass then starts nothing): check origin answers first.
        try:
            refs.read(ctx.checkout, refs.LEASE)
        except RuntimeError as e:
            raise RuntimeError("left the running Zuuba alone: %s" % e)
        old = running_here(ctx)
        for s in old:
            if not workers.stop_and_wait(ctx, s):
                # Never start beside a session that may still read the chat channel.
                raise RuntimeError("could not stop %s %s (by name or id): it is still listed; started nothing"
                                   % (label(ctx, s["name"]), workers.short_id(s)))
        ctx.watch_until = pass_deadline(ctx, time.monotonic())
        result = watch_once(ctx)
    finally:
        lock.close()
    action = result.get("action")
    if result.get("inbox") and result["inbox"] != "restore primary":
        return dict(result, restarted=True, message="Backup manager inbox is active")
    new_name = ctx.manager
    new = workers.live_session(ctx, new_name) if action in ("take", "start+renew", "renew") else None
    stopped_ids = [workers.short_id(s) for s in old]
    if new is None:
        # Nothing to run here is an answer, not a failure: no lease yet on a
        # standby (the machine in charge starts first), the user paused Zuuba,
        # or this machine stands by and its watcher carries out the orders.
        standing_by = "Zuuba runs on %s; this machine stands by and its watcher carries out the orders sent here" \
            % result.get("holder")
        expected = {"wait": "no machine runs Zuuba yet; start it on the machine in charge first",
                    "paused": "Zuuba is paused on every machine (lease resume to start it)",
                    "stand-by": standing_by, "stop": standing_by}
        why = expected.get(action) or (result.get("start") or {}).get("error") or result.get("note") \
            or result.get("error") or action
        stopped = ("Stopped old %s; " % joined(ctx, old)) if old else ""
        if action == "lost":
            # The manager may have started, but the lease moved under the
            # renew: the next watch, not this one, settles which machine runs it.
            msg = "%sthe lease moved while restarting; the next watch settles which machine runs Zuuba" % stopped
        else:
            msg = "%sstarted nothing: %s" % (stopped, why)
        return dict(result, ok=action in expected, restarted=False, stopped=stopped_ids, message=msg)
    nid = workers.short_id(new)
    if not old:
        msg = "No %s was running, started %s" % (label(ctx, new_name), nid)
    elif all(label(ctx, s["name"]) == label(ctx, new_name) for s in old):
        msg = "Stopped old %s, started new %s" % (joined(ctx, old), nid)
    else:
        msg = "Stopped old %s, started %s %s" % (joined(ctx, old), label(ctx, new_name), nid)
    return dict(result, ok=True, restarted=True, stopped=stopped_ids, new_id=nid, new_name=new_name, message=msg)


def cmd_restart(ctx, args):
    if args.dry_run:
        out(ctx.answer(restart_plan(ctx)))
        return
    answer = restart(ctx)
    out(ctx.answer(answer))
    if not answer["ok"]:
        raise SystemExit(1)


# --- names --------------------------------------------------------------------------

def machine_names(ctx):
    return [m["name"] for m in ctx.profile["machines"]["list"]]


def set_machine(ctx, name):
    """Record which machine this is, in its machine file and in this run."""
    ctx.machine = {"machine_version": 1, "project": ctx.slug, "name": name, "checkout": ctx.checkout}
    write_json(ctx.path("machine.json"), ctx.machine)
    ctx.name = name
    ctx.entry = next(m for m in ctx.profile["machines"]["list"] if m["name"] == name)
    ctx.role = "main" if name == ctx.profile["machines"]["in_charge"] else "standby"


def cmd_rename(ctx, args):
    """Give this machine another of the profile's names without a failover:
    when this machine holds the lease the lease is renamed with it, else the
    watch would read its own lease as another machine's and stop the manager.
    A relay left from before orders runs under the old name: it is stopped.
    Orders follow the new name, which the machine checks in under.

    The new name must already be in the profile's machines list: add it there
    first, rename the machine, then take the old name out."""
    new = re.sub(r"[^a-z0-9-]+", "-", args.name.strip().lower()).strip("-")
    if not new:
        fail("name this machine with one of the profile's machine names", 2)
    old = ctx.name
    if new == old:
        out(ctx.answer({"ok": True, "renamed": False, "machine": old, "message": "this machine is already named %s" % old}))
        return
    if new not in machine_names(ctx):
        fail("%s is not in the profile's machines list (%s): add it there first" % (new, ", ".join(machine_names(ctx))))
    os.environ.setdefault("ZUUBA_SID_TRIES", "30")
    lock = watch_lock(ctx, float(env_int("ZUUBA_LOCK_WAIT_S", 120)))
    if lock is None:
        fail("a watch is running on this machine and still holds its lock; try again in a minute")
    try:
        root = ctx.checkout
        sha, lease = refs.read(root, refs.LEASE)
        mine = ctx.state().get("install_id")
        if lease and new in (lease.get("holder"), lease.get("taken_from")):
            fail("the lease already uses the name %s for a machine; pick another name" % new)
        held = bool(lease) and lease.get("holder") == old and lease.get("holder_install") in (None, mine)
        for s in [s for s in ctx.ai.sessions() if s["name"] == ctx.relay(old) and live(s)]:
            if not workers.stop_and_wait(ctx, s):
                fail("could not stop the relay %s; renamed nothing" % workers.short_id(s))
        if held and not refs.write(root, refs.LEASE, sha, dict(lease, holder=new, renewed_at=now_utc().isoformat())):
            fail("the lease moved while renaming; renamed nothing, try again")
        set_machine(ctx, new)
        ctx.watch_until = pass_deadline(ctx, time.monotonic())
        result = watch_once(ctx)
    finally:
        lock.close()
    out(ctx.answer({"ok": True, "renamed": True, "from": old, "to": new, "lease_renamed": held,
                    "action": result.get("action"), "relay": result.get("relay"),
                    "message": "This machine is now %s%s" % (new, "; it still runs Zuuba" if held else "")}))


# --- the lease, by hand ---------------------------------------------------------------

UNCONFIRMED_LEASE = "the change may have reached the lease (%s): check zuuba lease status before retrying"


def cmd_lease(ctx, args):
    root, me, stale_s = ctx.checkout, ctx.name, ctx.stale_s
    sha, lease = refs.read(root, refs.LEASE)
    now = now_utc()
    mine = ctx.state().get("install_id")
    if args.action == "status":
        # checked_in: the machines `handoff --to` accepts, by the names it accepts.
        out(ctx.answer({"ok": True, "machine": me, "lease": lease,
                        "age_s": None if not lease else round(lease_age_s(lease, now)),
                        "holder_is_me": bool(lease) and lease.get("holder") == me,
                        "checked_in": checked_in(ctx, now, mine)}))
        return
    if args.action in ("pause", "resume"):
        if not lease:
            out(ctx.answer({"ok": False, "error": "there is no lease yet"}))
            return
        if args.action == "resume" and not lease.get("paused"):
            # Not paused means some machine runs the manager: resuming here would steal it.
            out(ctx.answer({"ok": False, "error": "Zuuba isn't paused (it runs on %s); to move it, hand it off from there"
                                                  % lease.get("holder")}))
            return
        claim = dict(lease, paused=(args.action == "pause"), renewed_at=now.isoformat())
        if args.action == "resume":
            # Resume here: this machine takes the lease, its next watch starts the manager.
            claim.update(holder=me, term=int(lease.get("term") or 0) + 1, holder_install=mine)
        try:
            took = refs.write(root, refs.LEASE, sha, claim)
        except refs.Unconfirmed as e:
            out(ctx.answer({"ok": False, "error": UNCONFIRMED_LEASE % e}))
            return
        if not took:
            out(ctx.answer({"ok": False, "error": "the lease moved; read it again"}))
            return
        out(ctx.answer({"ok": True, "paused": claim["paused"], "holder": claim["holder"]}))
        return
    # handoff: only the holder hands the lease on, to a named machine.
    if not lease or lease.get("holder") != me:
        out(ctx.answer({"ok": False, "handed_off": False, "error": "this machine (%s) does not hold the lease" % me}))
        return
    if not args.to or args.to == me:
        fail("--to <machine> names the machine to hand Zuuba to", 2)
    # Only to a machine whose watcher checked in lately: a name no watcher
    # answers to leaves nobody renewing, and the lease drifts back here later.
    hosts = checked_in(ctx, now, mine)
    if args.to not in [h["host"] for h in hosts]:
        named = ", ".join("%s (%d min ago)" % (h["host"], h["age_s"] // 60) for h in hosts)
        out(ctx.answer({"ok": False, "handed_off": False, "checked_in": hosts,
                        "error": "no machine named %s has checked in within %d min; %s" % (
                            args.to, stale_s // 60, ("machines that have: " + named) if named else
                            "no other machine has (its watcher isn't running: run install there)")}))
        return
    claim = dict(lease, holder=args.to, term=int(lease.get("term") or 0) + 1,
                 renewed_at=now.isoformat(), taken_from=me, holder_install=None)
    try:
        took = refs.write(root, refs.LEASE, sha, claim)
    except refs.Unconfirmed as e:
        out(ctx.answer({"ok": False, "handed_off": None, "error": UNCONFIRMED_LEASE % e}))
        return
    if not took:
        out(ctx.answer({"ok": False, "handed_off": False, "error": "the lease moved; read it again"}))
        return
    out(ctx.answer({"ok": True, "handed_off": True, "to": args.to, "term": claim["term"],
                    "next": "stop the manager here now; %s starts it at its next watch" % args.to}))


# --- install: this machine joins the project -------------------------------------------

class Refused(Exception):
    """This machine cannot join as asked; `code` is the exit status to give."""

    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


def which_machine(ctx, name=None):
    """The name this machine may join under: the one given, or the one it
    already has. Changes nothing. Raises Refused."""
    names = machine_names(ctx)
    known = ctx.machine.get("name")
    name = re.sub(r"[^a-z0-9-]", "-", name.lower()) if name else known
    if not name:
        raise Refused("say which machine this is: --name, one of %s" % ", ".join(names), 2)
    if name not in names:
        raise Refused("%s is not in the profile's machines list (%s)" % (name, ", ".join(names)), 2)
    if known and known != name:
        raise Refused("this machine is already installed as %s; use rename to change that" % known, 2)
    if not known:
        # A machine installing for the first time can't already hold the lease.
        # If the lease names it, another machine has the same name and both
        # would think they hold it.
        try:
            _, lease = refs.read(ctx.checkout, refs.LEASE)
        except RuntimeError:
            lease = None
        if lease and lease.get("holder") == name and lease_age_s(lease, now_utc()) < ctx.stale_s:
            raise Refused("another machine already runs Zuuba under the name %r: this one needs a name of its own in "
                          "the profile" % name)
    return name


def join(ctx, name=None, also_on_path=None):
    """Record which of the profile's machines this is, and make `watch` run
    every few minutes here (idempotent). `also_on_path` is a folder the
    watcher's sessions must find commands in beside this run's own PATH.
    Raises Refused."""
    name = which_machine(ctx, name)
    set_machine(ctx, name)
    state = ctx.state()
    if not state.get("install_id"):
        state["install_id"] = uuid.uuid4().hex  # tells two machines with one name apart
        ctx.save_state(state)
    # A background job starts with a bare PATH; carry the one this run has, so
    # the AI tool, git and the code host's tool resolve the same way.
    path = os.environ.get("PATH", "/usr/bin:/bin")
    if also_on_path and also_on_path not in path.split(os.pathsep):
        path = also_on_path + os.pathsep + path
    env = {"PATH": path, "HOME": os.path.expanduser("~"), "ZUUBA_HOME": ctx.home, "ZUUBA_SID_TRIES": "30"}
    job = ctx.mach.install_job(ctx.watch_job, [ctx.mach.python_for_jobs(), os.path.join(ROOT, "engine", "zuuba.py"), "watch", "--listen"],
                               ctx.profile["machines"]["watch_minutes"], env, ctx.path("watch.out"))
    if not job["ok"]:
        raise Refused("this machine did not load the watcher (%s); without it this machine never renews or takes over"
                      % job["error"])
    return {"ok": True, "machine": name, "role": ctx.role, "job": job["path"], "loaded": job["loaded"]}


def cmd_install(ctx, args):
    try:
        out(ctx.answer(join(ctx, args.name)))
    except Refused as e:
        fail(str(e), e.code)
