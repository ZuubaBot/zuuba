"""Proactive session monitoring for the lease holder while backup chat is active.

Watches open project sessions across every configured provider (workers,
interactive sessions, and desktop chats), alerting the owner on state changes:
waiting on input, finished/failed/stopped turns, or stalled working turns.
All state stays local to this host and is never written to shared git refs.
"""

import datetime as dt
import hashlib

import providers
import session_inventory
import timing
import workers
from base import session_message, now_utc, read_json, write_json

STALL_MINUTES = 45
STALL_REPEAT_MINUTES = 60
STALE_PRUNE_HOURS = 24
SHORT_WORKER_WINDOW_HOURS = 2
IDLE_GAP_RESET_MINUTES = 30
MAX_SENDS_PER_PASS = 20


def _parse_iso(value):
    if not value:
        return None
    try:
        when = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return when if when.tzinfo is not None else None
    except ValueError:
        return None


def _hash(text):
    return hashlib.sha1(str(text).encode("utf-8", "replace")).hexdigest()[:16]


def _in_quiet_hours(ctx):
    window = (ctx.profile.get("reach") or {}).get("quiet_hours")
    if not isinstance(window, dict) or not window.get("from") or not window.get("to"):
        return False
    local = timing.project_now(ctx)
    return timing.inside(local.hour * 60 + local.minute, window)


def _format_ask(ask):
    if not isinstance(ask, dict):
        return None, None
    kind = ask.get("kind")
    if kind == "question_dialog":
        qs = ask.get("questions") or []
        parts = []
        for q in qs if isinstance(qs, list) else []:
            if not isinstance(q, dict):
                continue
            qtext = q.get("question") or q.get("title") or ""
            if isinstance(qtext, str) and qtext.strip():
                parts.append(qtext.strip())
                opts = q.get("options") or []
                if isinstance(opts, list) and opts:
                    labels = []
                    for opt in opts[:5]:
                        if isinstance(opt, str) and opt.strip():
                            labels.append(opt.strip())
                        elif isinstance(opt, dict):
                            lbl = opt.get("label") or opt.get("title") or ""
                            if isinstance(lbl, str) and lbl.strip():
                                labels.append(lbl.strip())
                    if labels:
                        parts.extend("- " + label for label in labels)
        text = "\n".join(parts).strip()
        call_id = ask.get("call_id")
        key = str(call_id) if call_id not in (None, "") else (_hash(text) if text else None)
        return key, text[:500] if text else None
    if kind == "permission_prompt":
        tool = ask.get("tool") or "action"
        detail = (ask.get("detail") or "").strip()
        text = ("Permission needed (%s): %s" % (tool, detail)) if detail else ("Permission needed (%s)" % tool)
        call_id = ask.get("call_id")
        key = str(call_id) if call_id not in (None, "") else _hash(text)
        return key, text[:500]
    text = (ask.get("text") or "").strip()
    if text:
        return _hash(text), text[:500]
    return None, None


def _describe_ask(driver, source, row):
    sid = row.get("session_id")
    ask = None
    if sid:
        try:
            ask = driver.asking(sid)
        except (OSError, RuntimeError):
            ask = None
    key, text = _format_ask(ask)
    if not text and source == "desktop" and hasattr(driver, "desktop_progress"):
        try:
            prog = driver.desktop_progress(row)
            summary = (prog.get("summary") or "").strip()
            if summary:
                text = summary[:500]
                key = key or _hash(text)
        except (OSError, RuntimeError):
            pass
    controls = []
    if source == "desktop" and hasattr(driver, "desktop_actions"):
        try:
            controls = driver.desktop_actions(row) or []
        except (OSError, RuntimeError):
            controls = []
    kind = "Blocked" if isinstance(ask, dict) and ask.get("kind") == "permission_prompt" else "Question"
    return key or _hash(row.get("waiting_for") or "waiting"), text, controls, kind


def _read_progress(driver, source, row):
    if source == "desktop" and hasattr(driver, "desktop_progress"):
        try:
            prog = driver.desktop_progress(row) or {}
            summary = (prog.get("summary") or "").strip()
            return (summary[:400] if summary else None), prog.get("updated_at")
        except (OSError, RuntimeError):
            return None, None
    sid = row.get("session_id")
    if sid:
        try:
            _key, text = driver.final_message(sid)
            if text:
                return text.strip()[:400], None
        except (OSError, RuntimeError):
            pass
    return None, None


def _read_final(driver, source, row):
    sid = row.get("session_id")
    if sid:
        try:
            key, text = driver.final_message(sid)
            if text:
                return key or _hash(text), text.strip()[:500]
        except (OSError, RuntimeError):
            pass
    if source == "desktop" and hasattr(driver, "desktop_turn_status"):
        try:
            st = driver.desktop_turn_status(row) or {}
            summary = (st.get("summary") or "").strip()
            if summary:
                return st.get("key") or _hash(summary), summary[:500]
        except (OSError, RuntimeError):
            pass
    return None, None


def _read_terminal(driver, prev):
    if prev.get("source") == "desktop" and hasattr(driver, "desktop_turn_status"):
        try:
            st = driver.desktop_turn_status(prev) or {}
            status = st.get("status") or "unknown"
            summary = (st.get("summary") or "").strip()
            key = st.get("key") or (_hash(summary) if summary else None)
            return status, key, (summary[:500] if summary else None)
        except (OSError, RuntimeError):
            pass
    sid = prev.get("session_id")
    if sid:
        try:
            key, text = driver.final_message(sid)
            if text:
                return "completed", key or _hash(text), text.strip()[:500]
        except (OSError, RuntimeError):
            pass
    return "unknown", None, None


def _controls_hint(exact_name, controls):
    if not controls or not exact_name:
        return ""
    if any(ch in exact_name for ch in ("\n", "\r", "`")):
        return ""
    parts = []
    if "send" in controls:
        parts.append("- `session send %s` (instruction on next line)" % exact_name)
    if "stop" in controls:
        parts.append("- `session stop %s`" % exact_name)
    return ("**Controls**\n" + "\n".join(parts)) if parts else ""


def _session_key(provider, row):
    sid = row.get("session_id")
    if sid:
        return "%s:%s" % (provider, sid)
    return "%s:name:%s" % (provider, row.get("name") or "untitled")


def _clean_text(text, limit=400):
    if not text:
        return ""
    compact = " ".join(str(text).split())
    return (compact[:limit - 1] + "…") if len(compact) > limit else compact


def _alert_text(heading, name, body, limit, controls=""):
    sections = []
    if body and body.strip():
        detail = body.strip()
        if len(detail) > limit:
            detail = detail[:limit - 1].rstrip() + "…"
        sections.append(detail)
    if controls:
        sections.append(controls)
    return session_message(heading, name, "\n\n".join(sections))


def _record_worker_quota(ctx, provider, source, name, driver, text):
    """Cooldown a provider only for managed worker sessions, using a static
    reason so private transcript text is never written to shared git refs."""
    if source != "sessions" or not name or not ctx.worker_re.match(name) or not driver or not text:
        return
    if driver.is_quota_error(text):
        providers.record_cooldown(ctx, provider, "worker reached its usage limit")


def check(ctx, owner):
    """Inspect active project sessions and notify the owner on state changes.

    Returns {"ok", "sent", "deferred", "tracked", "unavailable"}.
    """
    if not owner:
        return {"ok": False, "sent": 0, "deferred": 0, "tracked": 0, "unavailable": 0}
    state_path = ctx.path("session-monitor.json")
    data = read_json(state_path)
    now = now_utc()
    now_iso = now.isoformat()
    if not data.get("initialized_at"):
        data["initialized_at"] = now_iso
    last_check = _parse_iso(data.get("last_check_at"))
    if not data.get("catchup_after") or (last_check and (now - last_check).total_seconds() > IDLE_GAP_RESET_MINUTES * 60):
        data["catchup_after"] = now_iso
    tracked = data.get("sessions") if isinstance(data.get("sessions"), dict) else {}
    deferred = data.get("deferred") if isinstance(data.get("deferred"), list) else []

    observations, unavailable = session_inventory.observations(ctx)
    unavail_set = {(u["provider"], u["source"]) for u in unavailable}
    seen_keys = set()
    alerts = []

    def queue_alert(dedupe, text, update_key=None, update_field=None, update_value=None):
        alerts.append({
            "dedupe": dedupe,
            "text": text,
            "update_key": update_key,
            "update_field": update_field,
            "update_value": update_value,
        })

    for provider, driver, source, row in observations:
        key = _session_key(provider, row)
        seen_keys.add(key)
        exact_name = str(row.get("name") or row.get("short_id") or row.get("session_id") or "Untitled")
        name = _clean_text(exact_name, 120) or "Untitled"
        state = row.get("state") or "idle"
        prev = tracked.get(key)
        rec = dict(prev or {})
        rec.update({
            "provider": provider,
            "source": source,
            "session_id": row.get("session_id"),
            "name": name,
            "exact_name": exact_name,
            "cwd": row.get("cwd"),
            "kind": row.get("kind") or "interactive",
            "state": state,
            "last_seen_at": now_iso,
            "missing_count": 0,
        })
        if row.get("desktop_store"):
            rec["desktop_store"] = row["desktop_store"]

        if prev is None:
            if state == "idle":
                fkey, _ftext = _read_final(driver, source, row)
                rec["notified_done"] = fkey or "baseline"
                rec["last_activity_at"] = now_iso
                rec.pop("current_ask_key", None)
            elif state == "waiting":
                ask_key, ask_text, controls, kind = _describe_ask(driver, source, row)
                rec["last_activity_at"] = now_iso
                rec["current_ask_key"] = ask_key
                text = _alert_text(kind, name, ask_text, 500, _controls_hint(exact_name, controls))
                queue_alert("ask:%s:%s" % (key, ask_key), text, key, "notified_ask", ask_key)
            else:
                rec.pop("current_ask_key", None)
                summary, updated_at = _read_progress(driver, source, row)
                parsed_u = _parse_iso(updated_at)
                if parsed_u and parsed_u <= now and (now - parsed_u).total_seconds() < 86400:
                    rec["last_activity_at"] = parsed_u.isoformat()
                else:
                    rec["last_activity_at"] = now_iso
                if summary:
                    rec["last_summary"] = summary
                if updated_at:
                    rec["last_progress_at"] = updated_at
            tracked[key] = rec
            continue

        prev_state = prev.get("state")
        if state == "waiting":
            rec["last_activity_at"] = now_iso
            rec.pop("notified_stall_at", None)
            ask_key, ask_text, controls, kind = _describe_ask(driver, source, row)
            rec["current_ask_key"] = ask_key
            if ask_key != prev.get("notified_ask"):
                text = _alert_text(kind, name, ask_text, 500, _controls_hint(exact_name, controls))
                queue_alert("ask:%s:%s" % (key, ask_key), text, key, "notified_ask", ask_key)
        elif state == "working":
            rec.pop("current_ask_key", None)
            summary, updated_at = _read_progress(driver, source, row)
            progressed = prev_state != "working"
            if progressed:
                rec.pop("notified_ask", None)
                rec.pop("notified_done", None)
                rec.pop("notified_stall_at", None)
            if summary and summary != prev.get("last_summary"):
                progressed = True
                rec["last_summary"] = summary
            if updated_at and updated_at != prev.get("last_progress_at"):
                progressed = True
                rec["last_progress_at"] = updated_at
            if progressed:
                rec["last_activity_at"] = now_iso
                rec.pop("notified_stall_at", None)
            elif not rec.get("last_activity_at"):
                rec["last_activity_at"] = now_iso
            last_act = _parse_iso(rec.get("last_activity_at")) or now
            idle_min = (now - last_act).total_seconds() / 60.0
            last_stall = _parse_iso(rec.get("notified_stall_at"))
            can_alert = last_stall is None or (now - last_stall).total_seconds() >= STALL_REPEAT_MINUTES * 60
            if timing.progress_updates_enabled(ctx) and idle_min >= STALL_MINUTES and can_alert:
                controls = []
                if source == "desktop" and hasattr(driver, "desktop_actions"):
                    try:
                        controls = driver.desktop_actions(row) or []
                    except (OSError, RuntimeError):
                        controls = []
                heading = "Progress"
                body = "There has been no visible progress for %d min." % int(idle_min)
                if rec.get("last_summary"):
                    body += "\n\n" + rec["last_summary"]
                text = _alert_text(heading, name, body, 450, _controls_hint(exact_name, controls))
                queue_alert("stall:%s" % key, text, key, "notified_stall_at", now_iso)
        else:
            rec.pop("notified_ask", None)
            rec.pop("current_ask_key", None)
            rec.pop("notified_stall_at", None)
            fkey, ftext = _read_final(driver, source, row)
            done_key = fkey or ("idle:" + now_iso if prev_state in ("working", "waiting") else None)
            should_notify = (
                (prev_state in ("working", "waiting") and done_key and done_key != prev.get("notified_done"))
                or (prev_state == "idle" and fkey and ftext and fkey != prev.get("notified_done"))
            )
            if should_notify:
                label = "finished"
                if source == "desktop" and hasattr(driver, "desktop_turn_status"):
                    status, _, _ = _read_terminal(driver, rec)
                    if status in ("working", "waiting"):
                        rec["state"] = status
                        tracked[key] = rec
                        continue
                    label = {"failed": "failed", "interrupted": "stopped", "stopped": "stopped"}.get(status, label)
                _record_worker_quota(ctx, provider, source, exact_name, driver, ftext)
                text = _alert_text(label.capitalize(), name, ftext, 450)
                queue_alert("done:%s:%s" % (key, done_key), text, key, "notified_done", done_key)
                rec["last_activity_at"] = now_iso
        tracked[key] = rec

    # Check previously tracked sessions that disappeared from live observations.
    for key in list(tracked.keys()):
        if key in seen_keys:
            continue
        rec = tracked[key]
        provider = rec.get("provider")
        source = rec.get("source")
        if (provider, source) in unavail_set:
            continue
        if rec.get("state") in ("working", "waiting"):
            try:
                driver = ctx.driver(provider)
            except RuntimeError:
                driver = None
            status, done_key, summary = _read_terminal(driver, rec) if driver else ("unknown", None, None)
            if not timing.progress_updates_enabled(ctx) and status not in ("completed", "failed", "interrupted", "stopped"):
                # Closing a window or losing its inventory row does not finish the turn.
                last_seen = _parse_iso(rec.get("last_seen_at")) or now
                if now - last_seen > dt.timedelta(hours=STALE_PRUNE_HOURS):
                    tracked.pop(key, None)
                continue
            if status in ("working", "waiting"):
                rec["missing_count"] = int(rec.get("missing_count") or 0) + 1
                if rec["missing_count"] < 2:
                    tracked[key] = rec
                    continue
                status = "stopped"
            label = {"failed": "failed", "interrupted": "stopped", "stopped": "stopped"}.get(status, "finished")
            done_key = done_key or ("gone:" + _hash(summary or rec.get("last_summary") or label))
            if done_key != rec.get("notified_done"):
                _record_worker_quota(ctx, provider, source, rec.get("exact_name") or rec.get("name"), driver, summary)
                text = _alert_text(label.capitalize(), rec.get("name") or "Session",
                                   summary or rec.get("last_summary"), 450)
                queue_alert("done:%s:%s" % (key, done_key), text, key, "notified_done", done_key)
            rec["state"] = "idle"
            rec["last_seen_at"] = now_iso
            rec.pop("notified_ask", None)
            rec.pop("current_ask_key", None)
            rec.pop("notified_stall_at", None)
            tracked[key] = rec
        else:
            last_seen = _parse_iso(rec.get("last_seen_at"))
            if last_seen and (now - last_seen).total_seconds() > STALE_PRUNE_HOURS * 3600:
                tracked.pop(key, None)

    # Catch short-lived tracked workers spawned recently (bounded well under
    # STALE_PRUNE_HOURS and anchored to active backup watching) that finished
    # between two passes without ever being observed working.
    catchup_after = _parse_iso(data.get("catchup_after")) or now
    window_floor = now - dt.timedelta(hours=SHORT_WORKER_WINDOW_HOURS)
    worker_cutoff = max(catchup_after, window_floor)
    reg = workers.load_registry(ctx)
    for wname, entry in (reg or {}).items():
        if not isinstance(entry, dict) or not ctx.worker_re.match(wname):
            continue
        sid = entry.get("session_id")
        provider = entry.get("driver") or ctx.profile["ai_tool"]["driver"]
        spawned_at = _parse_iso(entry.get("spawned_at"))
        if not sid or not spawned_at or spawned_at < worker_cutoff:
            continue
        key = "%s:%s" % (provider, sid)
        if key in seen_keys or key in tracked:
            continue
        if (provider, "sessions") in unavail_set:
            continue
        try:
            driver = ctx.driver(provider)
            fkey, ftext = driver.final_message(sid)
        except (OSError, RuntimeError):
            continue
        if not ftext:
            continue
        done_key = fkey or _hash(ftext)
        _record_worker_quota(ctx, provider, "sessions", wname, driver, ftext)
        tracked[key] = {
            "provider": provider,
            "source": "sessions",
            "session_id": sid,
            "name": _clean_text(wname, 120),
            "exact_name": wname,
            "cwd": entry.get("cwd"),
            "kind": "bg",
            "state": "idle",
            "last_seen_at": now_iso,
            "last_activity_at": now_iso,
        }
        text = _alert_text("Finished", _clean_text(wname, 120), ftext, 450)
        queue_alert("done:%s:%s" % (key, done_key), text, key, "notified_done", done_key)

    # Drop stale deferred alerts whose underlying condition already cleared.
    fresh_deferred = []
    for item in deferred:
        if not isinstance(item, dict) or not item.get("dedupe"):
            continue
        ukey = item.get("update_key")
        ufield = item.get("update_field")
        rec = tracked.get(ukey) if ukey else None
        if ufield == "notified_ask":
            if not rec or rec.get("state") != "waiting" or item.get("update_value") != rec.get("current_ask_key"):
                continue
        if ufield == "notified_stall_at":
            if not timing.progress_updates_enabled(ctx) or not rec or rec.get("state") != "working":
                continue
            last_act = _parse_iso(rec.get("last_activity_at")) or now
            if (now - last_act).total_seconds() < STALL_MINUTES * 60:
                continue
        fresh_deferred.append(item)

    # Merge new alerts into deferred queue (deduplicated; updates existing key in place).
    merged = []
    index_by_dedupe = {}
    for item in fresh_deferred:
        dkey = item["dedupe"]
        index_by_dedupe[dkey] = len(merged)
        merged.append(item)
    for item in alerts:
        dkey = item["dedupe"]
        if dkey in index_by_dedupe:
            merged[index_by_dedupe[dkey]] = item
        else:
            index_by_dedupe[dkey] = len(merged)
            merged.append(item)

    sent_count = 0
    remaining = []
    quiet = _in_quiet_hours(ctx)
    if quiet:
        remaining = merged
    else:
        for idx, item in enumerate(merged):
            if idx == MAX_SENDS_PER_PASS:
                remaining.extend(merged[idx:])
                break
            res = ctx.chat.send(item["text"], owner, ctx.chat_dir)
            if res.get("ok"):
                sent_count += 1
                ukey = item.get("update_key")
                ufield = item.get("update_field")
                if ukey and ufield and ukey in tracked:
                    tracked[ukey][ufield] = item.get("update_value")
            else:
                # Stop on the first transport failure so we never hold the watch
                # lock across dozens of sequential timeouts during a chat outage.
                remaining.extend(merged[idx:])
                break

    data["sessions"] = tracked
    data["deferred"] = remaining
    data["last_check_at"] = now_iso
    write_json(state_path, data)
    return {
        "ok": True,
        "sent": sent_count,
        "deferred": len(remaining),
        "tracked": len(tracked),
        "unavailable": len(unavailable),
    }
