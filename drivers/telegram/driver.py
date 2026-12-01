"""telegram: the chat channel driver for Telegram.

Everything Zuuba knows about Telegram is in this file: how a phone is paired
with the bot, who may message it, where the bot's token is kept and how to
tell that it works, and how to send a message when no session is there to do
it. The engine calls the functions listed in drivers/README.md and
nothing else.

The bot's token and the list of who may message it are in a state folder the
AI tool's bridge reads (`.env` and `access.json`). The engine asks the AI tool
driver where that folder is and passes it in as `state_dir`. Neither file is
ever copied into a profile or a repository.

Settings (environment):
  ZUUBA_NO_NOTIFY      send nothing, and never call Telegram at all (tests)
  ZUUBA_TELEGRAM_API   the Bot API's address (tests)
"""

import json
import os
import re
import time
import urllib.error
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


def _token(state_dir):
    try:
        with open(os.path.join(state_dir, ".env")) as fh:
            return next((line.split("=", 1)[1].strip() for line in fh if line.startswith("TELEGRAM_BOT_TOKEN=")), "")
    except OSError:
        return ""


def _api():
    return os.environ.get("ZUUBA_TELEGRAM_API") or "https://api.telegram.org"


def secret_status(state_dir):
    """Does this machine hold a bot token that Telegram accepts? Returns
    {"ok", "account", "problem"}: ok True with the bot's name, False when no
    token is saved or Telegram refused it, None when Telegram could not be
    asked. The token itself is never returned."""
    token = _token(state_dir)
    if not token:
        return {"ok": False, "account": None, "problem": "no bot token is saved on this machine"}
    if os.environ.get("ZUUBA_NO_NOTIFY"):
        return {"ok": True, "account": None, "problem": None}
    try:
        with urllib.request.urlopen(_api() + "/bot%s/getMe" % token, timeout=10) as r:
            answer = json.load(r)
        name = (answer.get("result") or {}).get("username") if answer.get("ok") else None
    except urllib.error.HTTPError:
        name = None   # Telegram answered, and the answer was no
    except (OSError, ValueError):
        return {"ok": None, "account": None, "problem": "Telegram could not be reached to check the bot token"}
    if not name:
        return {"ok": False, "account": None, "problem": "Telegram refused the bot token saved on this machine"}
    return {"ok": True, "account": "@" + name, "problem": None}


def save_secret(secret, state_dir):
    """Keep the bot token the user typed, in the bridge's own folder and
    nowhere else, readable by the user alone. Raises ValueError for something
    that is not a token at all."""
    secret = secret.strip()
    if not re.match(r"^[0-9]+:[A-Za-z0-9_-]+$", secret):
        raise ValueError("a bot token is a number, a colon, then letters and digits, all on one line")
    os.makedirs(state_dir, exist_ok=True)
    path = os.path.join(state_dir, ".env")
    try:
        with open(path) as fh:
            kept = [line for line in fh.read().splitlines() if not line.startswith("TELEGRAM_BOT_TOKEN=")]
    except OSError:
        kept = []
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write("\n".join(kept + ["TELEGRAM_BOT_TOKEN=" + secret]) + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def instructions(state_dir, account=None):
    """What to tell the user at the machine: {"secret": how to get the bot
    token, "pair": how to get a pairing code}. `account` is the bot's name,
    when the caller has it from secret_status."""
    return {"secret": "In Telegram, open a chat with @BotFather and send /newbot. It replies with a token: a number, "
                      "a colon, then letters. If another of your machines already runs Zuuba, use the same token as "
                      "that machine.",
            "pair": "On your phone, open Telegram and send %s any message. It replies with a 6-character code."
                    % (account or "your bot")}


def notify(text, owner_id, state_dir):
    """Best effort, straight to the Bot API, with no session involved. True
    when Telegram took the message."""
    if os.environ.get("ZUUBA_NO_NOTIFY"):
        return False
    token = _token(state_dir)
    if not (owner_id and token):
        return False
    base = _api()
    data = urllib.parse.urlencode({"chat_id": owner_id, "text": text}).encode()
    try:
        with urllib.request.urlopen(base + "/bot%s/sendMessage" % token, data=data, timeout=10) as r:
            return r.status == 200
    except OSError:
        return False
