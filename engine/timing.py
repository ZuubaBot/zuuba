"""timing: what time it is for the project, and whether a release may start.

Every time of day in a profile is in the profile's own time zone, which need
not be the zone of the machine the manager runs on. Working that out, and
weighing the windows, the daily limit, the user's hold and what the manager
has earned, is arithmetic: it is done here, never in a model's head.
"""

import datetime as dt

import refs
import shared
from base import now_utc, out

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
CRON_DAY = {"mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6, "sun": 0}


def zone(ctx):
    """The profile's time zone; None when this machine has no zone data (its
    own clock is used then)."""
    try:
        import zoneinfo
        return zoneinfo.ZoneInfo(ctx.profile["reach"]["timezone"])
    except Exception:
        return None


def project_now(ctx):
    z = zone(ctx)
    return now_utc().astimezone(z) if z else now_utc().astimezone()


def minutes(hhmm):
    return int(hhmm[:2]) * 60 + int(hhmm[3:])


def inside(minute, window):
    """Is this minute of the day inside the window? One that ends earlier
    than it starts runs past midnight."""
    start, end = minutes(window["from"]), minutes(window["to"])
    return start <= minute < end if start < end else (minute >= start or minute < end)


def progress_updates_enabled(ctx):
    """An empty progress schedule opts out of routine chat updates."""
    return ctx.profile.get("reach", {}).get("digests", {}).get("progress") != []


def jobs(ctx):
    """Everything the profile says happens at a time of day: (job, time, days)."""
    p = ctx.profile
    found = [("morning_report", p["reach"]["digests"]["morning"], DAYS)]
    found += [("progress_report", t, DAYS) for t in p["reach"]["digests"]["progress"]]
    found += [("error_triage", t, DAYS) for t in p["monitoring"]["triage_times"]]
    research = p["domain"]["research"]
    if research["days"]:
        found.append(("market_research", research["time"], research["days"]))
    bill = (p["budget"].get("cloud_bill") or {}).get("review")
    if bill and bill["days"]:
        found.append(("cloud_bill_review", bill["time"], bill["days"]))
    usage = p["monitoring"].get("usage_review")
    if usage and usage["days"]:
        found.append(("usage_review", usage["time"], usage["days"]))
    return found


def schedule(ctx):
    """Each job with its time in the profile's zone and, as a cron line, in
    this machine's own zone: the two differ when the manager's machine is
    somewhere else. Worked out for today, so it follows a clock change."""
    today = project_now(ctx)
    rows = []
    for job, at, days in jobs(ctx):
        there = today.replace(hour=int(at[:2]), minute=int(at[3:]), second=0, microsecond=0)
        here = there.astimezone()   # this machine's zone
        shift = (here.date() - there.date()).days
        local_days = sorted({CRON_DAY[DAYS[(DAYS.index(d) + shift) % 7]] for d in days})
        rows.append({"job": job, "at": at, "days": "daily" if len(days) == 7 else [d for d in DAYS if d in days],
                     "cron": "%d %d * * %s" % (here.minute, here.hour,
                                               "*" if len(days) == 7 else ",".join(str(d) for d in local_days))})
    return rows


def cmd_clock(ctx, _args):
    now = project_now(ctx)
    out(ctx.answer({"ok": True, "now": now.isoformat(timespec="minutes"), "timezone": ctx.profile["reach"]["timezone"],
                    "weekday": DAYS[now.weekday()],
                    # Inside quiet hours only an incident, or a release the user ordered, is worth a message.
                    "quiet_hours": inside(now.hour * 60 + now.minute, ctx.profile["reach"]["quiet_hours"]),
                    # `cron` is in this machine's own time, ready for a scheduler that runs here.
                    "schedule": schedule(ctx)}))


# --- releases -------------------------------------------------------------------

def window_answer(release, minute):
    """(open, why) for the windows alone."""
    for w in release["never"]:
        if inside(minute, w):
            return False, "inside hours when no release may start (%s to %s%s)" % (
                w["from"], w["to"], ": " + w["why"] if w.get("why") else "")
    if not any(inside(minute, w) for w in release["windows"]):
        return False, "outside the release windows (%s)" % ", ".join("%s to %s" % (w["from"], w["to"]) for w in release["windows"])
    return True, None


def next_open(release, now):
    """The next minute the windows are open, within two days; None if never."""
    for ahead in range(1, 2 * 24 * 60):
        t = now + dt.timedelta(minutes=ahead)
        if window_answer(release, t.hour * 60 + t.minute)[0]:
            return t.replace(second=0, microsecond=0).isoformat(timespec="minutes")
    return None


def releases_today(data, now):
    count = 0
    for stamp in (data.get("releases") or []):
        try:
            when = dt.datetime.fromisoformat(stamp).astimezone(now.tzinfo)
        except (TypeError, ValueError):
            continue
        count += when.date() == now.date()
    return count


def cmd_release(ctx, args):
    """check: may a release start now, and how much of it may the manager do
    alone? record: count one release as started."""
    release = ctx.profile["release"]
    now = project_now(ctx)
    if args.action == "record":
        def change(data):
            # Only the recent ones are kept: the count is per day.
            data["releases"] = ((data.get("releases") or []) + [now.isoformat(timespec="minutes")])[-20:]
        try:
            data = shared.update(ctx, change)
        except refs.Unconfirmed as e:
            out(ctx.answer({"ok": False, "recorded": None, "error": "the release may have been recorded (%s): check "
                                                                     "zuuba release check before recording it again" % e}))
            return
        out(ctx.answer({"ok": True, "recorded": True, "releases_today": releases_today(data, now)}))
        return
    _sha, data = refs.read(ctx.checkout, refs.SHARED)
    data = data or {}
    view = shared.view(ctx, data)
    today = releases_today(data, now)
    why_not = []
    if view["holds"]["releases"]:
        why_not.append("the user has put releases on hold")
    override = bool(getattr(args, "override", False))
    exempt = override or (args.urgent and release["urgent_fix_ignores_windows"])
    open_now, why = window_answer(release, now.hour * 60 + now.minute)
    if not exempt:
        if not open_now:
            why_not.append(why)
        if today >= release["max_per_day"]:
            why_not.append("%d of %d releases already started today" % (today, release["max_per_day"]))
    out(ctx.answer({
        "ok": True,
        "may_start": not why_not,
        "why_not": why_not,
        # How the manager goes about it when it may start: propose and wait
        # for the user's go, say so and wait out the heads-up, or just do it.
        "how": view["powers"]["deploy"]["level"],
        "heads_up_minutes": release["heads_up_minutes"],
        "urgent": bool(args.urgent),
        "override": override,
        "releases_today": today,
        "max_per_day": release["max_per_day"],
        "window_open": open_now,
        "next_open": None if open_now else next_open(release, now),
        "now": now.isoformat(timespec="minutes"),
    }))
