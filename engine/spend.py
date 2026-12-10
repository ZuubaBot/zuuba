"""spend: what the AI has cost today, against the profile's budget.

The AI tool driver counts; this module compares. Amounts are millions of
input-equivalent tokens (the profile's budget.ai.unit). Only the manager and
its workers (and a relay session left from before decision 0051) are counted
against the budget; the user's own sessions are never budgeted or stopped.
"""

import datetime as dt
import os

import profilestore
from base import out, read_json

M = 1_000_000
EMPTY = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "calls": 0, "iet": 0.0}


def limits(ctx):
    ai = ctx.profile["budget"]["ai"]
    day = ai["day"]
    # A machine may carry a lower cap of its own, as a backstop.
    if ctx.entry and "ai_day_budget" in ctx.entry:
        day = min(day, ctx.entry["ai_day_budget"])
    return {"day": day, "warn_pct": ai["warn_at_percent"], "hard_stop_pct": ai["hard_stop_percent"],
            "worker_warn": ai["worker_warn"], "worker_cap": ai["worker_cap"], "hour_burn": ai["burn_per_hour"]}


def session_names(ctx):
    """session id -> name, from live sessions and the registry (which
    remembers workers that have since stopped)."""
    names = {}
    for name, entry in read_json(ctx.path("workers.json")).items():
        for sid in (entry.get("sessions") or []) + [entry.get("session_id")]:
            if sid:
                names[sid] = name
    try:
        for s in ctx.all_sessions():
            if s["session_id"] and s["name"]:
                names[s["session_id"]] = s["name"]
    except RuntimeError:
        pass  # usage still answers from the tool's records alone
    return names


def _all_spend(ctx, since):
    """Aggregate spend across all AI tool drivers active for this project."""
    per_sid, per_model = {}, {}
    for _name, drv in ctx.ai_drivers():
        try:
            d_sid, d_model = drv.spend(since)
        except RuntimeError:
            continue
        for bucket, incoming in ((per_sid, d_sid), (per_model, d_model)):
            for key, acc in incoming.items():
                dst = bucket.setdefault(key, dict(EMPTY))
                for t in EMPTY:
                    dst[t] += acc.get(t, 0)
    return per_sid, per_model


def day_start(ctx):
    """Midnight today in the profile's time zone."""
    if os.environ.get("ZUUBA_TEST_DAY_START"):  # tests only: a day that began hours ago
        return dt.datetime.fromisoformat(os.environ["ZUUBA_TEST_DAY_START"])
    try:
        import zoneinfo
        now = dt.datetime.now(zoneinfo.ZoneInfo(ctx.profile["reach"]["timezone"]))
    except Exception:  # no time zone data on this machine: its own clock
        now = dt.datetime.now().astimezone()
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def budget_report(ctx):
    per_sid, _ = _all_spend(ctx, day_start(ctx))
    last_hour, _ = _all_spend(ctx, dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1))
    names = session_names(ctx)
    lim = limits(ctx)
    # Per NAME, not per session: a worker spawned again under its name keeps
    # paying against the same cap, so a restart never resets it.
    by_name, total = {}, 0.0
    for sid, acc in per_sid.items():
        name = names.get(sid)
        if not ctx.ours(name):
            continue
        total += acc["iet"]
        day_iet, hour_iet = by_name.get(name, (0.0, 0.0))
        by_name[name] = (day_iet + acc["iet"], hour_iet + last_hour.get(sid, EMPTY)["iet"])
    rows = []
    for name, (day_iet, hour_iet) in by_name.items():
        hour_m = round(hour_iet / M, 2)
        is_worker = bool(ctx.worker_re.match(name))  # the manager (and a leftover relay) is never capped or stopped
        rows.append({"name": name, "iet_m": round(day_iet / M, 2), "hour_m": hour_m,
                     "burning": is_worker and hour_m >= lim["hour_burn"],
                     "over_warn": is_worker and day_iet >= lim["worker_warn"] * M,
                     "over_cap": is_worker and day_iet >= lim["worker_cap"] * M})
    rows.sort(key=lambda r: -r["iet_m"])
    pct = 100 * total / (lim["day"] * M)
    return {
        "ok": True,
        "unit": ctx.profile["budget"]["ai"]["unit"],
        "day_used_m": round(total / M, 2),
        "day_budget_m": lim["day"],
        "day_used_pct": round(pct, 1),
        # Tell the user once the day passes this share.
        "warn": pct >= lim["warn_pct"],
        "dispatch_allowed": total < lim["day"] * M,
        # The ceiling: running workers carry on past the daily cap (no NEW work
        # starts) until this share of it, where every worker is stopped.
        "hard_stop": pct >= lim["hard_stop_pct"],
        "worker_warn_m": lim["worker_warn"],
        "worker_cap_m": lim["worker_cap"],
        "sessions": rows,
        "hour_burn_m": lim["hour_burn"],
        "over_cap": [r["name"] for r in rows if r["over_cap"]],
        # Spending fast in the last hour: a loop until its milestones say otherwise.
        "burning": [r["name"] for r in rows if r["burning"]],
    }


def cmd_usage(ctx, args):
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=args.hours)
    per_sid, per_model = _all_spend(ctx, since)
    names = session_names(ctx)
    total = dict(EMPTY)
    for acc in per_sid.values():
        for t in total:
            total[t] += acc[t]
    top = sorted(per_sid.items(), key=lambda kv: -kv[1]["iet"])
    out(ctx.answer({"ok": True, "hours": args.hours, "total": total, "by_model": per_model,
                    # A list, not a dict: the output is key-sorted, which would lose the ranking.
                    "by_session": [dict(acc, session=names.get(sid) or sid[:8]) for sid, acc in top[: args.top]]}))


def whole(n):
    return int(n) if float(n).is_integer() else n


def cmd_budget(ctx, args):
    """Today's spend against the budget. --set-* changes the profile itself,
    on the main branch, so every machine has the new number: only ever on the
    user's word."""
    changes, said = {}, []
    for key, val, label in (("day", args.set_day, "daily AI budget"),
                            ("worker_cap", args.set_worker_cap, "per-worker cap"),
                            ("worker_warn", args.set_worker_warn, "per-worker warning")):
        if val:
            changes["budget.ai." + key] = whole(val)
            said.append("%s %s -> %s" % (label, ctx.profile["budget"]["ai"][key], whole(val)))
    if changes:
        saved = profilestore.save(ctx.checkout, ctx.main, changes, "zuuba: %s (the user's order)" % ", ".join(said))
        if not saved["ok"]:
            out(ctx.answer(dict(saved, saved=False)))
            return
        ctx.profile, ctx.profile_source, ctx.profile_problem = profilestore.in_force(ctx.checkout, ctx.home)
        ctx.entry = next(m for m in ctx.profile["machines"]["list"] if m["name"] == ctx.name)
    out(ctx.answer(budget_report(ctx)))
