"""Read-only inventory for the manager, including open sessions across checked-in machines."""

import datetime as dt

import capacity
import orders
import refs
import workers
from base import now_utc, out

MAX_PEER_SESSIONS = 30
MAX_PEER_UNAVAILABLE = 10


def clean_title(text, limit=120):
    """A session's title as a check-in carries it: one line, at most `limit` characters."""
    return str(text or "").replace("\r", " ").replace("\n", " ").strip()[:limit] or "Untitled"


_clean_title = clean_title


def _age_s(at, now):
    try:
        when = dt.datetime.fromisoformat(str(at).replace("Z", "+00:00"))
        if when.tzinfo is None:
            return float("inf")
        return (now - when).total_seconds()
    except (ValueError, TypeError):
        return float("inf")


def observations(ctx):
    trees = capacity.linked_worktrees(ctx.checkout) or [ctx.checkout]
    sessions, unavailable = [], []
    for provider, driver in ctx.ai_drivers():
        by_id, internal_ids = {}, set()
        anonymous = []
        sources = [("sessions", driver.sessions, ())]
        if hasattr(driver, "external_sessions"):
            sources.append(("desktop", driver.external_sessions, (trees,)))
        for source, read, args in sources:
            try:
                rows = read(*args)
            except (OSError, RuntimeError):
                unavailable.append({"provider": provider, "source": source})
                continue
            for row in rows:
                sid = row.get("session_id")
                name = row.get("name") or ""
                # Desktop titles cannot establish ownership, even if they look like worker names.
                scoped = dict(row, name="") if source == "desktop" else row
                if not workers.in_project(ctx, scoped, trees):
                    continue
                internal = (source == "sessions" and
                            (name == ctx.manager or name.startswith((ctx.manager + "-inbox-", ctx.relay_prefix))))
                # A finished CLI worker stays in the provider registry for resume.
                # A desktop may subsequently open the same session under a new name.
                closed_background = (source == "sessions" and row["kind"] == "bg"
                                     and row["state"] == "idle" and not row.get("pid"))
                if not internal and (not capacity.live(row) or closed_background):
                    continue
                if internal:
                    if sid:
                        internal_ids.add(sid)
                    continue
                observed = (provider, driver, source, row)
                if sid:
                    # Prefer the visible desktop title when a managed worker is open there.
                    by_id[sid] = observed
                else:
                    anonymous.append(observed)
        sessions.extend(item for sid, item in by_id.items() if sid not in internal_ids)
        sessions.extend(anonymous)
    return sessions, unavailable


def twin_told(ctx):
    """Whether this install told the owner of another install under its name,
    seen within the takeover time (failover.twin_watch). Every check-in it
    writes says so, so the other install, reading it, stays quiet."""
    try:
        twin = ctx.state().get("twin")
    except (AttributeError, OSError, TypeError):
        return False
    if not isinstance(twin, dict) or twin.get("name") != orders.ref_name(getattr(ctx, "name", "")):
        return False
    return _age_s(twin.get("seen_at"), now_utc()) < getattr(ctx, "stale_s", 900)


def checkin_payload(ctx):
    """Compact, read-only session metadata safe for a machine's own check-in ref.

    Never includes transcript text, progress summaries, prompts, local paths, or session IDs.
    """
    rows, unavailable = observations(ctx)
    items = []
    for provider, _driver, source, r in rows[:MAX_PEER_SESSIONS]:
        raw_name = r.get("name") or r.get("short_id") or "Untitled"
        items.append({
            "name": _clean_title(raw_name, 120),
            "provider": str(provider),
            "state": str(r.get("state") or "idle"),
            "kind": str(r.get("kind") or "interactive"),
            "source": str(source),
        })
    payload = {
        "sessions": items,
        "sessions_unavailable": [
            {"provider": str(u.get("provider") or "unknown"), "source": str(u.get("source") or "unknown")}
            for u in unavailable[:MAX_PEER_UNAVAILABLE]
        ],
    }
    if len(rows) > MAX_PEER_SESSIONS:
        payload["sessions_truncated"] = len(rows) - MAX_PEER_SESSIONS
    if twin_told(ctx):
        payload["twin_told"] = True
    try:
        import delegate
        escs = delegate.open_escalations_metadata(ctx)
        if escs:
            payload["open_escalations"] = escs
        # Whether Zuuba may decide for the owner's sessions on this machine now
        # (the owner is away, or delegation is on), so the manager knows which
        # machines' sessions it may move along.
        payload["delegate_active"] = bool(delegate.is_active(ctx)[0])
        payload["sealed_replies"] = delegate.opens_sealed_replies(ctx)   # decision 0053
    except (OSError, RuntimeError, AttributeError):
        pass
    return payload


def _sanitize_peer_sessions(raw):
    items = []
    for item in raw[:MAX_PEER_SESSIONS]:
        if not isinstance(item, dict):
            continue
        name = _clean_title(item.get("name"), 120)
        provider = str(item.get("provider") or "unknown")[:40]
        state = str(item.get("state") or "unknown")[:30]
        kind = str(item.get("kind") or "interactive")[:30]
        source = str(item.get("source") or "sessions")[:30]
        items.append({"name": name, "provider": provider, "state": state, "kind": kind, "source": source})
    return items


def _sanitize_unavailable(raw):
    items = []
    for item in raw[:MAX_PEER_UNAVAILABLE]:
        if not isinstance(item, dict):
            continue
        items.append({
            "provider": str(item.get("provider") or "unknown")[:40],
            "source": str(item.get("source") or "unknown")[:40],
        })
    return items


def peer_snapshots(ctx):
    """Read recent check-in session metadata from other machines.

    Returns (peers, unavailable): `peers` is sorted newest-first; `unavailable` is True
    when origin could not be queried, within the time a watch has left when one runs.
    """
    checkout = getattr(ctx, "checkout", None)
    if not checkout:
        return [], False
    try:
        rows = refs.fetch_checkins(checkout, orders._net(ctx))
    except RuntimeError:
        return [], True
    now = now_utc()
    stale_s = getattr(ctx, "stale_s", 900)
    me = getattr(ctx, "name", None)
    state_fn = getattr(ctx, "state", None)
    mine = (state_fn() or {}).get("install_id") if callable(state_fn) else None
    newest = {}
    for r in rows:
        age = _age_s(r.get("at"), now)
        host = r.get("host")
        if age >= stale_s or not host or host == me or (mine and r.get("install_id") == mine):
            continue
        key = r.get("install_id") or "host:" + str(host)
        if key in newest and age >= newest[key][0]:
            continue
        raw_sessions = r.get("sessions")
        raw_unavail = r.get("sessions_unavailable")
        entry = {
            "machine": str(host),
            "role": r.get("role"),
            "observed_at": r.get("at"),
            "age_s": round(max(0.0, age)),
        }
        if isinstance(raw_sessions, list):
            entry["sessions"] = _sanitize_peer_sessions(raw_sessions)
            entry["unavailable"] = _sanitize_unavailable(raw_unavail) if isinstance(raw_unavail, list) else []
            truncated = r.get("sessions_truncated")
            if isinstance(truncated, int) and truncated > 0:
                entry["truncated"] = truncated
        else:
            entry["sessions"] = []
            entry["unavailable"] = [{"provider": "peer", "source": "check-in"}]
            entry["note"] = "machine has not published session metadata yet (update Zuuba there)"
        raw_escs = r.get("open_escalations")
        if isinstance(raw_escs, list) and raw_escs:
            clean_escs = []
            for item in raw_escs[:10]:
                if isinstance(item, dict) and item.get("id"):
                    clean_escs.append({
                        "id": str(item["id"])[:16],
                        "provider": str(item.get("provider") or "unknown")[:40],
                        "title": _clean_title(item.get("title"), 120),
                        "created_at": item.get("created_at"),
                    })
            if clean_escs:
                entry["open_escalations"] = clean_escs
        if isinstance(r.get("delegate_active"), bool):
            entry["delegate_active"] = r["delegate_active"]
        if r.get("sealed_replies") is True:
            entry["sealed_replies"] = True
        newest[key] = (age, entry)
    return [entry for _age, entry in sorted(newest.values(), key=lambda pair: pair[0])], False


def snapshot(ctx, include_progress=False, include_peers=False):
    rows, unavailable = observations(ctx)
    sessions = []
    for provider, driver, source, r in rows:
        item = {"name": (r.get("name") or r.get("short_id") or r.get("session_id") or "Untitled")[:160],
                "provider": provider, "state": r["state"], "kind": r["kind"]}
        if include_progress and source == "desktop" and hasattr(driver, "desktop_progress"):
            try:
                progress = driver.desktop_progress(r) or {}
                if progress.get("summary"):
                    item["summary"] = progress["summary"][:300]
                if progress.get("updated_at"):
                    item["updated_at"] = progress["updated_at"]
            except (OSError, RuntimeError):
                pass
        sessions.append(item)
    result = {"machine": ctx.name, "observed_at": now_utc().isoformat(), "sessions": sessions,
              "unavailable": unavailable}
    try:
        import delegate
        escs = delegate.open_escalations_metadata(ctx)
        if escs:
            result["open_escalations"] = escs
        result["delegate_active"] = bool(delegate.is_active(ctx)[0])
    except (OSError, RuntimeError, AttributeError):
        pass
    if include_peers:
        peers, peers_unavailable = peer_snapshots(ctx)
        result["other_machines"] = peers
        if peers_unavailable:
            result["other_machines_unavailable"] = True
    return result


def cmd_sessions(ctx, args):
    include_peers = not getattr(args, "local", False)
    out(ctx.answer(dict(ok=True, **snapshot(ctx, include_peers=include_peers))))
