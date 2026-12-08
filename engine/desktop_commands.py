"""Handle an owner's explicit desktop command against freshly observed project sessions."""

import re

import session_inventory
import spend


def parse(text):
    if not isinstance(text, str):
        return None
    if re.fullmatch(r"(?:how (?:are|are all) (?:my |the )?(?:desktop )?sessions (?:doing|progressing)|"
                    r"(?:what is|what's) the progress (?:of|on) (?:my |the )?(?:desktop )?sessions)[?.!]?",
                    text.strip(), re.I):
        return "progress", "", ""
    header, _, message = text.strip().partition("\n")
    match = re.fullmatch(r"/?session\s+(progress|send|stop|resume)(?:[ \t]+(.+))?", header.strip(), re.I)
    if not match:
        return None
    action, title = match.groups()
    return action.lower(), (title or "").strip(), message.strip()


def reply(ctx, command, *, progress_only=False):
    action, title, message = command
    if action != "progress" and not title:
        return "Name the exact desktop session in this message."
    if (action == "send" and not message) or (action in ("progress", "stop") and message):
        return "Use one line for the action and exact session title. For send, put the instruction on the next line."

    observations, unavailable = session_inventory.observations(ctx)
    rows = [(provider, driver, row) for provider, driver, source, row in observations if source == "desktop"]
    if title:
        rows = [(p, d, r) for p, d, r in rows if r["name"] == title]
    if action == "progress":
        lines = []
        for provider, driver, row in rows:
            try:
                progress = driver.desktop_progress(row) if hasattr(driver, "desktop_progress") else {}
                summary = progress.get("summary") or "No progress update available."
                when = progress.get("updated_at")
                if progress_only:
                    controls = "progress only on this connection"
                else:
                    actions = driver.desktop_actions(row) if hasattr(driver, "desktop_actions") else []
                    controls = ", ".join(actions) if actions else "unavailable"
                lines.append(f"{provider} · {row['name']} ({row['state']})\n{summary}"
                             + (f"\nUpdated {when}" if when else "") + f"\nControls: {controls}")
            except (OSError, RuntimeError):
                lines.append(f"{provider} · {row['name']} ({row['state']})\nProgress unavailable.")
        if unavailable:
            lines.append("Could not fully check: " + ", ".join(sorted({item["provider"] for item in unavailable})))
        if not rows:
            lines.insert(0, "No matching open desktop session found on " + ctx.name + ".")
        return "\n\n".join(lines)
    if unavailable:
        return "The host could not verify the complete session list. No command was sent."
    if len(rows) != 1:
        return ("That title matches multiple open sessions. Give one a unique title first." if rows
                else "No open desktop session has that exact title on " + ctx.name + ".")
    provider, driver, row = rows[0]
    if not hasattr(driver, "desktop_actions") or action not in driver.desktop_actions(row):
        return f"{provider} does not currently offer {action} for this desktop session."
    if action in ("send", "resume") and not spend.budget_report(ctx)["dispatch_allowed"]:
        return "The project has reached its daily AI budget. No instruction was sent."
    result = driver.desktop_control(row, action, message)
    return result.get("detail") or ("The provider accepted the request." if result.get("ok")
                                    else "The provider could not confirm the request. Check the desktop session.")


def cli(ctx, text):
    command = parse(text)
    if command is None or command[0] != "progress":
        raise RuntimeError("Only progress is available here. Session controls require the paired host-managed inbox.")
    return reply(ctx, command, progress_only=True)
