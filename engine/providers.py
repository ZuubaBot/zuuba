"""providers: live AI tool switching and automatic failover on quota limits.

Shared across machines in `refs.SHARED` (under "providers") and mirrored to
`providers.json` in this machine's Zuuba home so offline/single-machine runs
still see the latest override and cooldowns.

  zuuba provider status
  zuuba provider use <driver>
  zuuba provider auto
  zuuba provider cooldown <driver> [--minutes N] [--reason TEXT]
  zuuba provider clear <driver>

Zero AI tool names live here: every driver name is validated against the
shipped AI tool drivers on disk.
"""

import copy
import datetime as dt
import time

import shared
import spend
from base import fail, now_utc, out, read_json, write_json
from context import JOB_FALLBACK, JOBS, shipped

DEFAULT_COOLDOWN_MIN = 60


def _local_path(ctx):
    return ctx.path("providers.json")


def _clean_state(raw):
    raw = raw if isinstance(raw, dict) else {}
    override = raw.get("override") if isinstance(raw.get("override"), str) else None
    cooldowns = raw.get("cooldowns") if isinstance(raw.get("cooldowns"), dict) else {}
    return {"override": override, "cooldowns": dict(cooldowns)}


# One read of the code host per command: `status` alone used to read it twenty times.
_CACHE = {}
CACHE_SECONDS = 20


def load_state(ctx, local=False):
    """Read shared provider state from origin (refreshing this machine's mirror),
    falling back to the mirror when origin cannot be reached. `local` reads only
    the mirror: for hooks, which must never wait on the network. The watcher
    refreshes the mirror on every pass."""
    if local:
        return _clean_state(read_json(_local_path(ctx)))
    key = ctx.checkout
    hit = _CACHE.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return copy.deepcopy(hit[1])
    try:
        _, data = shared.read(ctx)
        if isinstance(data, dict) and "providers" in data:
            st = _clean_state(data["providers"])
            _CACHE[key] = (time.monotonic(), copy.deepcopy(st))
            if st != _clean_state(read_json(_local_path(ctx))):
                write_json(_local_path(ctx), st)
            return st
    except RuntimeError:
        pass
    return _clean_state(read_json(_local_path(ctx)))


def _save_state(ctx, mutate):
    """Apply `mutate(state)` to both the shared ref (when origin is reachable)
    and the local mirror."""
    result = {}
    try:
        def change(data):
            st = _clean_state(data.get("providers"))
            mutate(st)
            data["providers"] = st
            result["state"] = st
        shared.update(ctx, change)
    except RuntimeError:
        st = _clean_state(read_json(_local_path(ctx)))
        mutate(st)
        result["state"] = st
    write_json(_local_path(ctx), result["state"])
    _CACHE.pop(ctx.checkout, None)
    return result["state"]


def _parse_iso(value):
    try:
        when = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return when if when.tzinfo is not None else None
    except ValueError:
        return None


def active_cooldowns(ctx, state=None):
    """{driver: {"until", "reason", "remaining_minutes"}} for unexpired cooldowns."""
    st = state if state is not None else load_state(ctx)
    now = now_utc()
    active = {}
    for drv, info in (st.get("cooldowns") or {}).items():
        if not isinstance(info, dict):
            continue
        until = _parse_iso(info.get("until"))
        if until and until > now:
            rem = max(1, int((until - now).total_seconds() // 60) + 1)
            active[drv] = {"until": until.isoformat(), "reason": str(info.get("reason") or "rate limited"),
                           "remaining_minutes": rem}
    return active


def cooldown_minutes(ctx):
    return int(ctx.profile["ai_tool"].get("cooldown_minutes") or DEFAULT_COOLDOWN_MIN)


def record_cooldown(ctx, driver_name, reason, minutes=None, until=None):
    now = now_utc()
    mins = int(minutes) if minutes else cooldown_minutes(ctx)
    target = now + dt.timedelta(minutes=mins)
    if until is not None:
        parsed = until if isinstance(until, dt.datetime) else _parse_iso(until)
        if parsed and parsed.tzinfo is not None and parsed > target:
            target = min(parsed, now + dt.timedelta(days=14))
    until_iso = target.isoformat()
    why = str(reason or "quota or rate limit reached").strip()[:200]

    def mutate(st):
        st.setdefault("cooldowns", {})[driver_name] = {"until": until_iso, "reason": why}

    return _save_state(ctx, mutate)


def clear_cooldown(ctx, driver_name):
    def mutate(st):
        (st.get("cooldowns") or {}).pop(driver_name, None)

    return _save_state(ctx, mutate)


def set_override(ctx, driver_name):
    def mutate(st):
        st["override"] = driver_name

    return _save_state(ctx, mutate)


def spend_by_driver(ctx):
    """{driver_name: day_iet_m} for Zuuba's own sessions today."""
    caps = (ctx.profile["budget"]["ai"].get("by_driver") or {})
    if not caps:
        return {}
    since = spend.day_start(ctx)
    names = spend.session_names(ctx)
    totals = {}
    for drv_name, drv in ctx.ai_drivers():
        if drv_name not in caps:
            continue
        try:
            per_sid, _ = drv.spend(since)
        except RuntimeError:
            continue
        iet = 0.0
        for sid, acc in per_sid.items():
            if ctx.ours(names.get(sid)):
                iet += acc.get("iet", 0.0)
        totals[drv_name] = round(iet / spend.M, 2)
    return totals


QUOTA_TEXT_MAX = 300


def quota_in_final(driver, session_id, text):
    """Did this session's turn end on the provider's usage limit?

    A driver that can read the provider's own error record says so
    (`session_quota`; None when it cannot find the record). Otherwise only a short final message that is itself a
    limit notice counts: a report that mentions a 429 or a rate limit it fixed
    is work, not an outage."""
    if session_id and hasattr(driver, "session_quota"):
        try:
            known = driver.session_quota(session_id)
        except (OSError, RuntimeError, ValueError):
            known = None
        if known is not None:
            return bool(known)
    text = str(text or "").strip()
    return bool(text) and len(text) <= QUOTA_TEXT_MAX and bool(driver.is_quota_error(text))


def settings_for(ctx, kind, driver_name):
    """{model, effort, advisor} for `kind` on `driver_name`. Uses the project's
    profile entry when `driver_name` matches the job's configured driver, and
    the target driver's own DEFAULT_JOBS when switching to another driver."""
    if driver_name == ctx.job_driver_name(kind):
        job = ctx.job(kind)
        return {"model": job["model"], "effort": job.get("effort"), "advisor": job.get("advisor")}
    drv = ctx.driver(driver_name)
    defaults = getattr(drv, "DEFAULT_JOBS", {}) or {}
    cur = kind
    while cur not in defaults and cur in JOB_FALLBACK:
        cur = JOB_FALLBACK[cur]
    job = defaults.get(cur) or defaults.get("build") or {}
    return {"model": job.get("model"), "effort": job.get("effort"), "advisor": job.get("advisor")}


def candidate_drivers(ctx, kind, explicit_driver=None, state=None):
    """Ordered deduplicated list of AI tool drivers to try for `kind`."""
    if explicit_driver:
        return [explicit_driver]
    st = state if state is not None else load_state(ctx)
    override = st.get("override")
    configured = ctx.job_driver_name(kind)
    fallback = list(ctx.profile["ai_tool"].get("fallback") or ())
    order = []
    for name in ([override] if override else []) + [configured] + fallback:
        if name and name not in order:
            order.append(name)
    return order


def pick_candidates(ctx, kind, explicit_driver=None, local=False, state=None):
    """(eligible_drivers, skipped_reasons) for spawning `kind` right now.

    An explicit `--driver` bypasses cooldown and per-driver caps so a direct
    user order is never silently overridden; automatic selection skips
    cooled-down or per-driver-capped providers and records why each was skipped.
    `local` reads only this machine's mirror of the shared state.
    """
    st = state if state is not None else load_state(ctx, local=local)
    candidates = candidate_drivers(ctx, kind, explicit_driver=explicit_driver, state=st)
    if explicit_driver:
        return candidates, []
    cooldowns = active_cooldowns(ctx, st)
    caps = ctx.profile["budget"]["ai"].get("by_driver") or {}
    used = spend_by_driver(ctx) if caps else {}
    eligible, skipped = [], []
    for drv_name in candidates:
        if drv_name in cooldowns:
            cd = cooldowns[drv_name]
            skipped.append({"driver": drv_name, "why": "cooled down until %s (%s)" % (cd["until"], cd["reason"])})
            continue
        if drv_name in caps and used.get(drv_name, 0.0) >= caps[drv_name]:
            skipped.append({"driver": drv_name, "why": "daily driver cap reached (%sM of %sM)"
                            % (used.get(drv_name, 0.0), caps[drv_name])})
            continue
        eligible.append(drv_name)
    return eligible, skipped


def status_view(ctx, state=None):
    st = state if state is not None else load_state(ctx)
    cooldowns = active_cooldowns(ctx, st)
    caps = ctx.profile["budget"]["ai"].get("by_driver") or {}
    used = spend_by_driver(ctx) if caps else {}
    effective = {}
    for kind in JOBS:
        eligible, _skipped = pick_candidates(ctx, kind, state=st)
        effective[kind] = eligible[0] if eligible else None
    return {
        "ok": True,
        "primary": ctx.profile["ai_tool"]["driver"],
        "override": st.get("override"),
        "fallback": list(ctx.profile["ai_tool"].get("fallback") or ()),
        "cooldown_minutes": cooldown_minutes(ctx),
        "cooldowns": cooldowns,
        "by_driver_caps": caps,
        "by_driver_used_m": used,
        "effective_by_job": effective,
    }


def cmd_provider(ctx, args):
    available = shipped("ai_tool")
    if args.action == "status":
        out(ctx.answer(status_view(ctx)))
        return
    if args.action == "auto":
        st = set_override(ctx, None)
        out(ctx.answer(status_view(ctx, st)))
        return
    if not args.driver or args.driver not in available:
        fail("name a shipped AI tool driver (%s)" % ", ".join(available), 2)
    if args.action == "use":
        st = set_override(ctx, args.driver)
        out(ctx.answer(status_view(ctx, st)))
    elif args.action == "cooldown":
        st = record_cooldown(ctx, args.driver, args.reason or "marked unavailable", args.minutes)
        out(ctx.answer(status_view(ctx, st)))
    elif args.action == "clear":
        st = clear_cooldown(ctx, args.driver)
        out(ctx.answer(status_view(ctx, st)))
