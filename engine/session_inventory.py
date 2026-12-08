"""Read-only inventory for the local manager, including the owner's open sessions."""

import capacity
import workers
from base import now_utc, out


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


def snapshot(ctx, include_progress=False):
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
    return {"machine": ctx.name, "observed_at": now_utc().isoformat(), "sessions": sessions,
            "unavailable": unavailable}


def cmd_sessions(ctx, _args):
    out(ctx.answer(dict(ok=True, **snapshot(ctx))))
