"""workers: the sessions Zuuba runs, and the ones waiting on somebody.

Two kinds of session are Zuuba's: the manager (one, on the machine in
charge) and workers (they build). All are started, listed and stopped through
the AI tool driver. Another machine takes the manager's orders through its
watcher (orders.py); a relay session left from before that is stopped.
"""

import datetime as dt
import hashlib
import json
import os
import shutil
import time

import capacity
import providers
import spend
from base import env_int, fail, out, read_json, write_json
from capacity import live
from context import shipped


# --- the registry: every session Zuuba started here, by name -----------------------

def load_registry(ctx):
    return read_json(ctx.path("workers.json"))


def record_session(ctx, name, extra, driver_name=None):
    """Find the live session called `name` (it can take a moment to be listed)
    and record its id. Returns the id, or None."""
    drv_name = driver_name or ctx.profile["ai_tool"]["driver"]
    drv = ctx.driver(drv_name)
    sid = None
    for _attempt in range(env_int("ZUUBA_SID_TRIES", 10)):
        rows = [s for s in drv.sessions() if s["name"] == name and live(s) and s["session_id"]]
        if rows:
            sid = rows[-1]["session_id"]
            break
        time.sleep(0.5)
    if sid:
        registry = load_registry(ctx)
        # Every session ever run under this name stays listed, so a re-spawn or
        # a restart of the manager never drops the earlier run's spend out of
        # the budget.
        earlier = (registry.get(name) or {}).get("sessions") or []
        registry[name] = dict(extra, driver=drv_name, session_id=sid, sessions=sorted(set(earlier) | {sid}),
                              spawned_at=dt.datetime.now(dt.timezone.utc).isoformat())
        write_json(ctx.path("workers.json"), registry)
    return sid


def live_session(ctx, name):
    for s in ctx.all_sessions():
        if s["name"] == name and live(s):
            return s
    return None


# --- spawn and resume -------------------------------------------------------------

def cmd_spawn(ctx, args):
    name = args.name
    if not ctx.worker_re.match(name):
        fail("worker names look like %s-w-<issue>-<words>: lowercase, digits, dashes (got %r)" % (ctx.slug, name), 2)
    if not os.path.isfile(args.brief):
        fail("brief file not found: %s" % args.brief, 2)
    if args.size != "standard" and args.job != "build":
        fail("--size is for a building job; %s has one model" % args.job, 2)
    explicit_driver = getattr(args, "driver", None)
    if explicit_driver and explicit_driver not in shipped("ai_tool"):
        fail("Zuuba has no driver for an AI tool named %s (it ships: %s)"
             % (explicit_driver, ", ".join(shipped("ai_tool"))), 2)
    if any(s["name"] == name and live(s) for s in ctx.all_sessions()):
        out(ctx.answer({"ok": False, "spawned": False, "error": "a live session is already named %s" % name}))
        return
    if not args.force:
        load = capacity.machine_load(ctx)
        if not load["can_dispatch"]:
            out(ctx.answer({"ok": False, "spawned": False, "error": "at capacity: " + "; ".join(load["why_not"])}))
            return
    # The budget is NOT bypassed by --force: only the user raises it.
    budget = spend.budget_report(ctx)
    if not budget["dispatch_allowed"]:
        out(ctx.answer({"ok": False, "spawned": False,
                        "error": "today's AI budget is spent (%sM of %sM input-equivalent tokens)"
                                 % (budget["day_used_m"], budget["day_budget_m"])}))
        return
    os.makedirs(ctx.path("briefs"), exist_ok=True)
    brief_path = ctx.path("briefs", name + ".md")
    shutil.copyfile(args.brief, brief_path)
    # The worker is told its own job and size, so that a helper it starts for
    # the same work runs on the same settings (the workflow rulebook).
    started_for = "the %s job" % args.job + (" at size %s" % args.size if args.job == "build" else "")
    prompt = ("You are a Zuuba worker named %s, started for %s. Read your brief at %s and carry it out. "
              "The brief overrides any playbook step it names." % (name, started_for, brief_path))
    kind = args.job if args.size == "standard" else "build_" + args.size
    cwd = args.cwd or ctx.checkout
    eligible, skipped = providers.pick_candidates(ctx, kind, explicit_driver=explicit_driver)
    if not eligible:
        reasons = "; ".join("%s: %s" % (s["driver"], s["why"]) for s in skipped) or "no AI tool driver available"
        out(ctx.answer({"ok": False, "spawned": False, "error": "no available AI tool driver (%s)" % reasons,
                        "skipped_drivers": skipped}))
        return
    configured_driver = ctx.job_driver_name(kind)
    started, drv_name, settings, attempts = None, None, None, list(skipped)
    for cand in eligible:
        drv = ctx.driver(cand)
        cand_settings = providers.settings_for(ctx, kind, cand)
        try:
            res = drv.start(name, prompt, cwd, cand_settings["model"], cand_settings["effort"],
                            advisor=cand_settings["advisor"])
        except OSError as e:
            res = {"ok": False, "unstarted": True, "error": str(e)}
        if res["ok"]:
            started, drv_name, settings = res, cand, cand_settings
            break
        err = res.get("error") or "start failed"
        quota_hit = bool(drv.is_quota_error(err))
        if quota_hit:
            providers.record_cooldown(ctx, cand, err)
        attempts.append({"driver": cand, "why": err, "quota_exhausted": quota_hit})
        if explicit_driver or (not quota_hit and not res.get("unstarted")):
            out(ctx.answer({"ok": False, "spawned": False, "error": err, "driver": cand, "quota_exhausted": quota_hit,
                            "skipped_drivers": attempts}))
            return
    if not started:
        reasons = "; ".join("%s: %s" % (a["driver"], a["why"]) for a in attempts)
        out(ctx.answer({"ok": False, "spawned": False,
                        "error": "all candidate AI tool drivers exhausted (%s)" % reasons,
                        "skipped_drivers": attempts}))
        return
    # The session id is what `resume` continues and what the budget is charged
    # to, so a worker without one is reported as a failure, not a success. The
    # settings it started on are kept, so a resumed worker carries on with them.
    sid = record_session(ctx, name, dict(settings, brief=brief_path, cwd=cwd, job=kind), driver_name=drv_name)
    result = {"ok": sid is not None, "spawned": True, "name": name, "id": started["short_id"],
              "session_id": sid, "brief": brief_path, "job": kind, "driver": drv_name, "model": settings["model"],
              "effort": settings["effort"], "advisor": settings["advisor"]}
    if drv_name != configured_driver and attempts:
        result["switched_from"] = configured_driver
        result["skipped_drivers"] = attempts
    if sid is None:
        result["error"] = ("started, but its session id never appeared in the AI tool's list; "
                           "resume and the budget cannot see it: stop it and spawn again")
    out(ctx.answer(result))


def cmd_resume(ctx, args):
    """Deliver a message to a worker whose process has stopped.

    A live worker is messaged by the manager directly; a stopped one has no
    inbox, so it is continued in the background under the same session id with
    the message as its next prompt, on the model and effort it was started on."""
    entry = load_registry(ctx).get(args.name)
    sid = (entry or {}).get("session_id")
    if not sid:
        out(ctx.answer({"ok": False, "resumed": False, "error": "no session id recorded for %s" % args.name}))
        return
    expected = getattr(args, "expect_session", None)
    if expected is not None and sid != expected:
        out(ctx.answer({"ok": False, "resumed": False, "error": "the worker's session changed"}))
        return
    drv_name = (entry or {}).get("driver") or ctx.profile["ai_tool"]["driver"]
    drv = ctx.driver(drv_name)
    if any(s["session_id"] == sid and live(s) for s in drv.sessions()):
        out(ctx.answer({"ok": False, "resumed": False, "error": "%s is still running; message it directly" % args.name}))
        return
    r = drv.resume(sid, args.name, args.message, entry.get("cwd") or ctx.checkout,
                   entry.get("model"), entry.get("effort"), entry.get("advisor"))
    if not r["ok"]:
        out(ctx.answer({"ok": False, "resumed": False, "error": r["error"]}))
        return
    out(ctx.answer({"ok": True, "resumed": True, "name": args.name, "session_id": sid, "driver": drv_name}))


def cmd_stop(ctx, args):
    """Stop one of this project's workers and wait until it is gone. The
    manager is not stopped this way: the lease decides where it runs."""
    if not ctx.worker_re.match(args.name):
        fail("stop is for one of this project's workers (%s-w-...); the manager and relays are stopped "
             "through the lease" % ctx.slug, 2)
    row = live_session(ctx, args.name)
    if not row:
        out(ctx.answer({"ok": True, "stopped": False, "name": args.name, "note": "no live session by that name"}))
        return
    stopped = stop_and_wait(ctx, row)
    result = {"ok": bool(stopped), "stopped": bool(stopped), "name": args.name}
    if not stopped:
        result["error"] = "could not stop %s: it is still listed" % args.name
    out(ctx.answer(result))


# --- pending: what is each waiting session asking? --------------------------------

def in_project(ctx, session, trees):
    """Is this session part of this project? One of Zuuba's by name, or one
    working inside the project's checkout or a worktree of it. Sessions in
    other projects on the same machine are not this manager's to read."""
    if ctx.ours(session["name"]):
        return True
    cwd = session.get("cwd")
    if not cwd:
        return False
    cwd = os.path.realpath(cwd)
    return any(cwd == t or cwd.startswith(t + os.sep) for t in trees)


def is_worker_exchange(text):
    return isinstance(text, str) and text.lstrip().startswith(("ASK WORKER ", "WORKER ANSWER "))


def cmd_pending(ctx, args):
    """Sessions in this project that need the manager: every one waiting on
    input (with what it asks), and every one that went idle with a final
    message not reported before (kind "finished": a report with follow-ups or
    a question in plain text), and every one the AI tool refused or broke
    off (kind "failed", with its error). Workers and the user's own sessions alike: a
    session that ends with a question is work waiting on someone.

    Seen messages are remembered, so each finished message is reported once.
    --peek reports without remembering (another machine's watcher uses it: its
    answer crosses machines and may not be read); --ack ID=KEY remembers one
    once the manager has it.

    --new (only with --peek) leaves out what an earlier --new already reported.
    What a run reports is remembered until the next run. A waiting session is
    the same row while its ask (the driver's call_id tells a question asked
    again apart) and what it waits for are."""
    if args.new and not args.peek:
        fail("--new only goes with --peek: what it reports is never marked seen", 2)
    seen_path = ctx.path("seen.json")
    seen = read_json(seen_path)
    if args.ack:
        for pair in args.ack:
            sid, _, key = pair.partition("=")
            if sid and key:
                seen[sid] = key
        write_json(seen_path, seen)
        out(ctx.answer({"ok": True, "acked": len(args.ack)}))
        return
    trees = capacity.linked_worktrees(ctx.checkout) or [ctx.checkout]
    rows, newly_seen, unavailable = [], {}, []
    handled_sids, internal_sids = set(), set()
    for s in ctx.all_sessions():
        if not in_project(ctx, s, trees):
            continue
        name, sid = s["name"], s["session_id"] or ""
        if name == ctx.manager or name.startswith((ctx.manager + "-inbox-", ctx.relay_prefix)):
            if sid:
                internal_sids.add(sid)
            if name.startswith(ctx.manager + "-inbox-"):
                continue
        closed_bg = s.get("kind") == "bg" and s.get("state") in ("idle", "ended") and not s.get("pid")
        if sid and not closed_bg:
            handled_sids.add(sid)
        drv = ctx.driver(s.get("driver"))
        base = {"name": name, "kind": s["kind"], "worker": bool(ctx.worker_re.match(name)),
                "waiting_for": s["waiting_for"], "cwd": s["cwd"]}
        if s["state"] == "waiting":
            rows.append(dict(base, session_id=sid, ask=drv.asking(sid)))
            continue
        if s["state"] == "ended" and s.get("error") and name != ctx.manager and not name.startswith(ctx.relay_prefix):
            # The AI tool refused or broke off the run: reported once for each run, as a failure.
            error = str(s["error"])
            key = "failed:" + hashlib.sha256((str(s.get("run") or "") + error).encode("utf-8")).hexdigest()[:16]
            if seen.get(sid) != key:
                ask = {"kind": "failed", "text": error[-3000:]}
                if drv.is_quota_error(error):
                    ask["quota_exhausted"] = True
                    if not args.peek:
                        providers.record_cooldown(ctx, s.get("driver") or ctx.profile["ai_tool"]["driver"],
                                                  "worker reached its usage limit")
                rows.append(dict(base, session_id=sid, key=key, driver=s.get("driver"), ask=ask))
                newly_seen[sid] = key
            continue
        if s["state"] != "idle" or name == ctx.manager or name.startswith(ctx.relay_prefix):
            continue
        key, text = drv.final_message(sid)
        if not text or seen.get(sid) == key:
            continue
        quota_hit = providers.quota_in_final(drv, sid, text)
        if quota_hit and not args.peek:
            providers.record_cooldown(ctx, s.get("driver") or ctx.profile["ai_tool"]["driver"],
                                      "worker reached its usage limit")
        ask = {"kind": "finished", "text": text[-3000:]}
        if quota_hit:
            ask["quota_exhausted"] = True
        rows.append(dict(base, session_id=sid, key=key, driver=s.get("driver"), ask=ask))
        if sid:
            handled_sids.add(sid)
        if not (base["worker"] and is_worker_exchange(text)):
            newly_seen[sid] = key
    for provider, drv in ctx.ai_drivers():
        if not hasattr(drv, "external_sessions"):
            continue
        try:
            ext_rows = drv.external_sessions(trees)
        except (OSError, RuntimeError):
            unavailable.append({"provider": provider, "source": "desktop"})
            continue
        for s in ext_rows:
            # Desktop titles cannot establish ownership, even if they look like worker names.
            if not in_project(ctx, dict(s, name=""), trees):
                continue
            sid = s.get("session_id") or ""
            if sid and (sid in handled_sids or sid in internal_sids):
                continue
            name = s.get("name") or sid[:8] or "Untitled"
            base = {"name": name, "kind": s.get("kind") or "interactive", "worker": False,
                    "waiting_for": s.get("waiting_for"), "cwd": s.get("cwd"), "driver": provider, "source": "desktop"}
            if s.get("state") == "waiting":
                ask = drv.asking(sid)
                if not ask and hasattr(drv, "desktop_progress"):
                    try:
                        prog = drv.desktop_progress(s)
                        if prog.get("summary"):
                            ask = {"kind": "last_message", "text": prog["summary"]}
                    except (OSError, RuntimeError):
                        pass
                rows.append(dict(base, session_id=sid, ask=ask))
                continue
            if s.get("state") != "idle":
                continue
            key, text = drv.final_message(sid)
            if not text or seen.get(sid) == key:
                continue
            ask = {"kind": "finished", "text": text[-3000:]}
            rows.append(dict(base, session_id=sid, key=key, ask=ask))
            newly_seen[sid] = key
    if newly_seen and not args.peek:
        seen.update(newly_seen)
        write_json(seen_path, seen)
    if args.new:
        rows = only_new(ctx, rows)
    payload = {"ok": True, "waiting": rows}
    if unavailable:
        payload["unavailable"] = unavailable
    out(ctx.answer(payload))


def only_new(ctx, rows):
    """The rows an earlier `pending --new` did not report. A finished message
    is the same row while its key is; a waiting session while its ask and
    what it waits for are."""
    def ident(row):
        what = row.get("key") or json.dumps([row["ask"], row["waiting_for"]], sort_keys=True)
        return "%s|%s" % (row.get("session_id") or row["name"],
                          hashlib.sha1(what.encode("utf-8")).hexdigest()[:16])
    sent_path = ctx.path("sent.json")
    sent = read_json(sent_path)
    now = [(ident(row), row) for row in rows]
    write_json(sent_path, {i: True for i, _ in now})
    return [row for i, row in now if i not in sent]


# --- the manager, and the relay it once had --------------------------------------

def start_manager(ctx, channel=True, allow_sleep=False):
    """Start the manager here unless one is live. Returns the result dict."""
    running = live_session(ctx, ctx.manager)
    if running:
        return {"ok": True, "started": False, "already_running": True, "pid": running["pid"],
                "attach": ctx.ai.watch_hint(ctx.manager)}
    job = ctx.job("manager")
    started = ctx.ai.start(ctx.manager, ctx.ai.playbook_prompt("manager"), ctx.checkout, job["model"],
                           job.get("effort"), channel=ctx.channel if channel else None, advisor=job.get("advisor"))
    if not started["ok"]:
        return {"ok": False, "started": False, "error": started["error"]}
    sid = record_session(ctx, ctx.manager, {"cwd": ctx.checkout})
    pid = next((s["pid"] for s in ctx.ai.sessions() if s["name"] == ctx.manager and s["session_id"] == sid), None)
    # No sleep while on mains power, for as long as the manager lives.
    awake = bool(pid) and not allow_sleep and ctx.mach.keep_awake(pid=pid)
    result = {"ok": sid is not None, "started": True, "pid": pid, "session_id": sid,
              "kept_awake_on_power": awake, "attach": ctx.ai.watch_hint(ctx.manager)}
    if sid is None:
        # Don't leave it running unlisted: the next watch would start another,
        # and each would read the one chat channel.
        if started["short_id"]:
            ctx.ai.stop(started["short_id"])
        result["error"] = ("the AI tool returned, but no live session named %s appeared in its list "
                           "(stopped it again). Its output: %s" % (ctx.manager, started["output"]))
    return result


def cmd_start(ctx, args):
    import failover
    import manager_inbox
    import refs

    if manager_inbox.configured(ctx):
        lock = failover.watch_lock(ctx)
        if lock is None:
            fail("the watcher is managing the chat reader; try again shortly")
        try:
            _, lease = refs.read(ctx.checkout, refs.LEASE)
            if (lease or {}).get("manager_inbox"):
                out(ctx.answer({"ok": True, "started": False, "message": "The backup manager inbox is active"}))
                return
            result = start_manager(ctx, not args.no_channel, args.allow_sleep)
        finally:
            lock.close()
    else:
        result = start_manager(ctx, not args.no_channel, args.allow_sleep)
    out(ctx.answer(result))
    if result.get("error") and not result.get("started"):
        raise SystemExit(1)


def ensure_relay(ctx, want):
    """Start (want) or stop the relay session under this machine's name. The
    watcher only stops it now: orders replaced it (orders.py)."""
    name = ctx.relay()
    relays = [s for s in ctx.ai.sessions() if live(s) and s["name"] == name]
    if want and not relays:
        job = ctx.job("relay")
        ctx.ai.start(name, ctx.ai.playbook_prompt("relay"), ctx.checkout, job["model"], job.get("effort"),
                     advisor=job.get("advisor"))
        record_session(ctx, name, {"cwd": ctx.checkout})
        return "started"
    if not want and relays:
        for s in relays:
            ctx.ai.stop(s["short_id"] or s["session_id"] or s["name"])
        return "stopped"
    return "unchanged"


def stop_manager(ctx):
    s = live_session(ctx, ctx.manager)
    if s:
        ctx.ai.stop(s["short_id"] or s["session_id"] or ctx.manager)
        return True
    return False


def short_id(s):
    return s["short_id"] or (s["session_id"] or "")[:8] or "?"


def gone(ctx, row):
    key = row["session_id"] or row["short_id"]
    drv = ctx.driver(row.get("driver"))
    return not any(live(s) and (s["session_id"] or s["short_id"]) == key for s in drv.sessions())


def stop_and_wait(ctx, row):
    """Stop `row` by name, else by its short id, until the list no longer shows
    it. Returns what stopped it, or None.

    The name is tried once: a tool may refuse a name that matches more than
    one session, which no retry fixes. The id is retried until
    ZUUBA_STOP_WAIT_S: a stop can also fail for a moment while the tool's
    background service restarts (right after the tool updates itself). A failed
    stop whose session is gone anyway counts as stopped."""
    wait_s = env_int("ZUUBA_STOP_WAIT_S", 30)
    drv = ctx.driver(row.get("driver"))
    name, sid = row["name"], row["short_id"] or row["session_id"]
    tries = ([(name, False)] if name and name != sid else []) + ([(sid, True)] if sid else [])
    for target, retry in tries:
        deadline = time.monotonic() + wait_s
        while True:
            stopped = drv.stop(target)
            if gone(ctx, row):
                return target
            if stopped:
                while time.monotonic() < deadline:  # stopped: wait for the list to drop it
                    time.sleep(0.5)
                    if gone(ctx, row):
                        return target
                break
            if not retry or time.monotonic() >= deadline:
                break
            time.sleep(1.0)
    return None
