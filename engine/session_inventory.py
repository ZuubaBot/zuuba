"""Read-only inventory for the local manager, including the owner's open sessions."""

import capacity
import workers
from base import now_utc, out


def snapshot(ctx):
    trees = capacity.linked_worktrees(ctx.checkout) or [ctx.checkout]
    sessions, unavailable = [], []
    for provider, driver in ctx.ai_drivers():
        seen = set()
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
                if sid and sid in seen:
                    continue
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
                if sid:
                    seen.add(sid)
                if internal:
                    continue
                sessions.append({"name": (name or row.get("short_id") or sid or "Untitled")[:160],
                                 "provider": provider, "state": row["state"], "kind": row["kind"]})
    return {"machine": ctx.name, "observed_at": now_utc().isoformat(), "sessions": sessions,
            "unavailable": unavailable}


def cmd_sessions(ctx, _args):
    out(ctx.answer(dict(ok=True, **snapshot(ctx))))
