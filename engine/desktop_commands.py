"""Handle an owner's explicit desktop command against freshly observed project sessions.

A title open on this machine is acted on here. A title open on one other
checked-in machine is sent there as an order (orders.py), which that machine's
watcher carries out against its own sessions; only the machine running Zuuba
may send one.
"""

import re

import delegate
import orders
import session_inventory
import spend
from base import env_int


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
    action = action.lower()
    title = (title or "").strip()
    message = message.strip()
    if action == "send" and not message and title.startswith('"'):
        quoted = re.fullmatch(r'"([^"]+)"\s+(.+)', title, re.S)
        if quoted:
            title, message = quoted.group(1).strip(), quoted.group(2).strip()
    return action, title, message


def command_text(command):
    """The owner's command in the one form parse() reads back the same."""
    action, title, message = command
    return ("session %s %s" % (action, title)).strip() + ("\n" + message if message else "")


def _send_to_peer(ctx, host, command):
    """Send the owner's command, with the title exactly as they typed it, to
    the machine the title is open on, and wait a little for its answer."""
    action, title, _message = command
    if len(command_text(command).encode("utf-8")) > orders.MAX_TEXT:
        return (f"That instruction is longer than the {orders.MAX_TEXT // 1024} KB another machine takes. Shorten it. "
                f"No command was sent.")
    try:
        posted = orders.post(ctx, host, "desktop", {"text": command_text(command)})
    except orders.MaybeSent as unsure:
        # The push may still land: "session progress" says what that machine answered, if it was.
        orders.remember_control(ctx, host, unsure.oid, title, action)
        return (f'"{title}" is open on {host}. The code host did not confirm the command in time, so it may have been '
                f'sent: "session progress" shows {host}\'s answer if it was. Check there before sending it again.')
    except RuntimeError as error:
        return f'"{title}" is open on {host}, but the code host could not be reached ({error}). No command was sent.'
    if not posted.get("ok"):
        return f'"{title}" is open on {host}, not {ctx.name}, and could not be sent there: {posted["error"]}.'
    result = orders.wait_result(ctx, host, posted["id"], env_int("ZUUBA_ORDER_WAIT_S", orders.DESKTOP_WAIT_S))
    if result is None:
        orders.remember_control(ctx, host, posted["id"], title, action)
        return (f'Sent to {host}. Its watcher has not confirmed yet; "session progress" shows its answer once it '
                f'does.')
    return orders.describe_control(host, result)


def reply(ctx, command, *, progress_only=False, forward=True):
    """The answer to the owner's command. `forward` is False on a machine
    carrying out another machine's order: it acts on its own sessions only."""
    action, title, message = command
    if action != "progress" and not title:
        return "Name the exact desktop session in this message."
    if (action == "send" and not message) or (action in ("progress", "stop") and message):
        return "Use one line for the action and exact session title. For send, put the instruction on the next line."

    observations, unavailable = session_inventory.observations(ctx)
    peers, peers_unavailable = session_inventory.peer_snapshots(ctx)
    rows = [(provider, driver, row) for provider, driver, source, row in observations if source == "desktop"]
    # A check-in carries a title cleaned and cut short: a title is the same one
    # when it is exactly the same, or the same once cleaned that way.
    wanted = session_inventory.clean_title(title)
    if title:
        rows = [(p, d, r) for p, d, r in rows
                if r["name"] == title or session_inventory.clean_title(r["name"]) == wanted]
    remote_rows = [
        (peer, s)
        for peer in peers
        for s in (peer.get("sessions") or [])
        if s.get("source") == "desktop" and (not title or s.get("name") == wanted)
    ]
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
        for peer, s in remote_rows:
            age_min = max(0, int(peer.get("age_s") or 0) // 60)
            age_text = "just now" if age_min == 0 else f"{age_min} min ago"
            machine = peer["machine"]
            lines.append(
                f"{machine} · {s['provider']} · {s['name']} ({s['state']})\n"
                f"Observed {age_text} via check-in (live progress shows only on {machine})."
            )
        if unavailable:
            lines.append("Could not fully check: " + ", ".join(sorted({item["provider"] for item in unavailable})))
        for peer in peers:
            peer_unavail = peer.get("unavailable") or []
            if peer_unavail:
                if peer.get("note"):
                    lines.append(f"Could not check {peer['machine']}: {peer['note']}")
                else:
                    provs = ", ".join(sorted({item.get("provider", "unknown") for item in peer_unavail}))
                    lines.append(f"Could not fully check {peer['machine']}: {provs}")
        if peers_unavailable:
            lines.append("Could not check other machines.")
        if not rows and not remote_rows:
            if peers:
                checked = ", ".join(p["machine"] for p in peers)
                lines.insert(0, f"No matching open desktop session found on {ctx.name} (also checked: {checked}).")
            else:
                lines.insert(0, "No matching open desktop session found on " + ctx.name + ".")
        if forward:
            # What other machines answered to commands they had not confirmed in time.
            try:
                lines.extend(orders.confirmed_controls(ctx))
            except OSError:
                lines.append("Could not read the answers other machines sent back.")
        return "\n\n".join(lines)
    if unavailable:
        return "The host could not verify the complete session list. No command was sent."
    if len(rows) + len(remote_rows) > 1:
        # Here and on another machine is as ambiguous as twice here.
        places = ([ctx.name] if rows else []) + sorted({peer["machine"] for peer, _s in remote_rows})
        return (f"That title matches multiple open sessions (on {', '.join(places)}). Give one a unique title "
                f"first. No command was sent.")
    if forward and peers_unavailable and not rows:
        return "The other machines could not be checked just now, so no command was sent. Send it again in a minute."
    if remote_rows:
        host = remote_rows[0][0]["machine"]
        if not forward:
            return f'"{title}" is open on {host}, not {ctx.name}.'
        return _send_to_peer(ctx, host, command)
    if not rows:
        return "No open desktop session has that exact title on " + ctx.name + "."
    provider, driver, row = rows[0]
    if action == "send":
        # A question its hook may still hold takes the message as the owner's answer.
        eid = delegate.open_escalation_for(ctx, provider, row.get("session_id"), row.get("name"))
        if eid:
            return delegate.handle_owner_reply(ctx, eid, message)["reply"]
    if not hasattr(driver, "desktop_actions") or action not in driver.desktop_actions(row):
        why = driver.desktop_unavailable(row, action) if hasattr(driver, "desktop_unavailable") else None
        if isinstance(why, str) and why:
            return f'{provider} cannot take {action} for "{row["name"]}" on {ctx.name}: {why} Nothing was sent.'
        return f"{provider} does not currently offer {action} for this desktop session."
    if action in ("send", "resume") and not spend.budget_report(ctx)["dispatch_allowed"]:
        return "The project has reached its daily AI budget. No instruction was sent."
    result = driver.desktop_control(row, action, message)
    return result.get("detail") or ("The provider accepted the request." if result.get("ok")
                                    else "The provider could not confirm the request. Check the desktop session.")


def cli(ctx, text):
    """`zuuba desktop`: the owner's own message, as the manager received it."""
    command = parse(text)
    if command is None:
        raise RuntimeError("That is not a session command: session progress, send, stop or resume, with the exact "
                           "session title.")
    return reply(ctx, command)
