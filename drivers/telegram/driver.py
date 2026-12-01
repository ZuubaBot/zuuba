"""telegram: the chat channel driver for Telegram.

Everything Zuuba knows about Telegram is in this file: how a phone is paired
with the bot, who may message it, and how to send a message when no session is
there to do it. The engine calls the functions listed in drivers/README.md and
nothing else.

The bot's token and the list of who may message it are in a state folder the
AI tool's bridge reads (`.env` and `access.json`). The engine asks the AI tool
driver where that folder is and passes it in as `state_dir`. Neither file is
ever copied into a profile or a repository.

Settings (environment):
  ZUUBA_NO_NOTIFY      send nothing (tests)
  ZUUBA_TELEGRAM_API   the Bot API's address (tests)
"""

import json
import os
import re
import time
import urllib.parse
import urllib.request

NAME = "telegram"


class BadCode(ValueError):
    """The code typed is not a pairing code at all: bad usage, not a refusal."""


def _access_path(state_dir):
    return os.path.join(state_dir, "access.json")


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp, path)


def pair(code, state_dir):
    """Approve the pairing code the bot sent the user, then lock the bot to
    the people approved so nobody else even gets a code. It is the user typing
    the code at their own machine that approves, never a message."""
    code = code.strip().lower()
    if not re.match(r"^[0-9a-f]{6}$", code):
        raise BadCode("a pairing code is 6 letters and digits (a-f, 0-9), got %r" % code)
    path = _access_path(state_dir)
    try:
        with open(path) as fh:
            access = json.load(fh)
    except (OSError, ValueError):
        return {"ok": False, "paired": False, "error": "no pending pairing: message the bot first"}
    entry = (access.get("pending") or {}).get(code)
    if not entry:
        return {"ok": False, "paired": False, "error": "that code is not pending: message the bot again for a new one"}
    if int(entry.get("expiresAt") or 0) < time.time() * 1000:
        return {"ok": False, "paired": False, "error": "that code expired: message the bot again for a new one"}
    sender = str(entry.get("senderId"))
    allow = [str(x) for x in access.get("allowFrom") or []]
    if sender not in allow:
        allow.append(sender)
    access["allowFrom"] = allow
    del access["pending"][code]
    access["dmPolicy"] = "allowlist"
    _write(path, access)
    os.makedirs(os.path.join(state_dir, "approved"), exist_ok=True)
    with open(os.path.join(state_dir, "approved", sender), "w") as fh:
        fh.write(str(entry.get("chatId") or sender))
    return {"ok": True, "paired": True, "owner": sender, "locked_to_approved": True}


def owner(state_dir):
    """The user this machine's bot is paired with, or None."""
    try:
        with open(_access_path(state_dir)) as fh:
            allow = json.load(fh).get("allowFrom") or []
        if allow:
            return str(allow[0])
    except (OSError, ValueError, AttributeError):
        pass
    return None


def ensure_access(owner_id, state_dir):
    """A machine taking over has never paired: let the owner through and
    nobody else, before its bridge starts. Never widens a list that exists,
    never re-opens a bot the user turned off."""
    if not owner_id:
        return False
    path = _access_path(state_dir)
    try:
        with open(path) as fh:
            access = json.load(fh)
        if access.get("allowFrom") or access.get("dmPolicy") == "disabled":
            return False
    except (OSError, ValueError):
        access = {"groups": {}, "pending": {}}
    access.update(dmPolicy="allowlist", allowFrom=[str(owner_id)])
    _write(path, access)
    return True


def notify(text, owner_id, state_dir):
    """Best effort, straight to the Bot API, with no session involved. True
    when Telegram took the message."""
    if os.environ.get("ZUUBA_NO_NOTIFY"):
        return False
    try:
        with open(os.path.join(state_dir, ".env")) as fh:
            token = next((line.split("=", 1)[1].strip() for line in fh if line.startswith("TELEGRAM_BOT_TOKEN=")), "")
    except OSError:
        token = ""
    if not (owner_id and token):
        return False
    base = os.environ.get("ZUUBA_TELEGRAM_API") or "https://api.telegram.org"
    data = urllib.parse.urlencode({"chat_id": owner_id, "text": text}).encode()
    try:
        with urllib.request.urlopen(base + "/bot%s/sendMessage" % token, data=data, timeout=10) as r:
            return r.status == 200
    except OSError:
        return False
