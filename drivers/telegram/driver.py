"""telegram: the chat channel driver for Telegram.

Everything Zuuba knows about Telegram is in this file: how a phone is paired
with the bot, who may message it, where the bot's token is kept and how to
tell that it works, how to send a message when no session is there to do it,
and how the Markdown the manager writes becomes Telegram's own formatting. The engine calls the functions listed in drivers/README.md and
nothing else.

The bot's token and the list of who may message it are in a state folder the
AI tool's bridge reads (`.env` and `access.json`). The engine asks the AI tool
driver where that folder is and passes it in as `state_dir`. Neither file is
ever copied into a profile or a repository.

Settings (environment):
  ZUUBA_NO_NOTIFY      send nothing, and never call Telegram at all (tests)
  ZUUBA_TELEGRAM_API   the Bot API's address (tests)
"""

import hashlib
import hmac
import html
import json
import os
import re
import ssl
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


def shared_key(state_dir):
    """32 bytes that only the owner's machines can make: derived from the bot's
    token, which each of them keeps and the code host never sees. None when
    this machine holds no token. The token itself is never returned."""
    token = _token(state_dir)
    if not token:
        return None
    return hmac.new(token.encode("utf-8"), b"zuuba-machines-v1", hashlib.sha256).digest()


def _api():
    return os.environ.get("ZUUBA_TELEGRAM_API") or "https://api.telegram.org"


# Where an operating system keeps the certificates it trusts, for a Python
# that brought an empty store of its own (python.org's macOS build does until
# its "Install Certificates" step is run): macOS and the BSDs, then Debian.
SYSTEM_CERTIFICATES = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt")


def _tls():
    """Python's own trust, or the system's when Python's store is empty.
    Without this, such a Python refuses every certificate Telegram shows."""
    context = ssl.create_default_context()
    if context.cert_store_stats().get("x509_ca"):
        return context
    for path in (os.environ.get("SSL_CERT_FILE"),) + SYSTEM_CERTIFICATES:
        if path and os.path.isfile(path):
            try:
                context.load_verify_locations(cafile=path)
                return context
            except (OSError, ssl.SSLError):
                continue
    return context


def _open(url, data=None, timeout=10):
    return urllib.request.urlopen(url, data=data, timeout=timeout, context=_tls())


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
        with _open(_api() + "/bot%s/getMe" % token) as r:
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


def inbox_owner(state_dir):
    """Only the paired owner's private chat can issue fallback manager orders."""
    try:
        with open(_access_path(state_dir)) as fh:
            access = json.load(fh)
        if access.get("dmPolicy") == "allowlist" and access.get("allowFrom"):
            return str(access["allowFrom"][0])
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return None


def receive_one(state_dir, owner_id, offset):
    """Peek one update. The next request acknowledges it by advancing the offset."""
    if not owner_id or owner_id != inbox_owner(state_dir):
        raise RuntimeError("The fallback inbox needs a paired, enabled owner")
    token = _token(state_dir)
    if not token or os.environ.get("ZUUBA_NO_NOTIFY"):
        raise RuntimeError("The chat inbox is unavailable")
    params = {"limit": 1, "timeout": 1}
    if offset is not None:
        params["offset"] = offset
    try:
        with _open(_api() + "/bot%s/getUpdates" % token, urllib.parse.urlencode(params).encode(), timeout=5) as resp:
            answer = json.load(resp)
        if not answer.get("ok"):
            raise ValueError()
        rows = answer["result"]
        if not rows:
            return None
        row = rows[0]
        update = {"id": int(row["update_id"])}
        msg = row.get("message") or {}
        sender, chat = msg.get("from") or {}, msg.get("chat") or {}
        if (chat.get("type") == "private" and str(chat.get("id")) == owner_id
                and str(sender.get("id")) == owner_id and not sender.get("is_bot")
                and isinstance(msg.get("message_id"), int)):
            update.update(reply_to=msg["message_id"], text=msg.get("text"))
            replied = msg.get("reply_to_message")
            if isinstance(replied, dict) and isinstance(replied.get("message_id"), int):
                update["reply_to_message_id"] = replied["message_id"]
        return update
    except (ValueError, KeyError, TypeError, OSError, IndexError):
        # A transport exception can contain the bot token in its URL.
        raise RuntimeError("The chat inbox could not be read") from None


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
    return send(text, owner_id, state_dir)["ok"]


# --- the manager's messages, formatted --------------------------------------------
#
# The manager writes the Markdown an AI writes anyway. Telegram shows that as
# raw asterisks and pipes, and its own Markdown dialect refuses a message over
# one unescaped full stop. So the Markdown is turned into the small set of HTML
# Telegram reads (b, i, s, code, pre, a, blockquote), where only &, < and > need
# escaping, and a message Telegram still refuses goes again as the plain text
# it was written as. Headings become a bold line, list items a number, a table
# a vertical list of labeled values.

LIMIT = 4096   # Telegram's longest message, in characters

_FENCE = re.compile(r"^\s*(```|~~~)\s*([\w+-]*)\s*$")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
_LIST_ITEM = re.compile(r"^([ \t]*)(?:[-*+•]|([0-9]{1,9})[.)])\s+(.*)$")
_RULE = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
_QUOTE = re.compile(r"^\s{0,3}>\s?(.*)$")
_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_INLINE = [
    (re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*"), "b"),
    (re.compile(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)"), "b"),
    (re.compile(r"~~(?=\S)(.+?)(?<=\S)~~"), "s"),
    (re.compile(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])"), "i"),
    (re.compile(r"(?<![\w_])_(?=[^\s_])(.+?)(?<=[^\s_])_(?![\w_])"), "i"),
]


def _inline(text):
    """One line of Markdown as Telegram HTML. Code and links are set aside
    first so nothing inside them is read as formatting."""
    kept = []

    def keep(fragment):
        kept.append(fragment)
        return "\x00%d\x00" % (len(kept) - 1)

    text = re.sub(r"`([^`\n]+)`", lambda m: keep("<code>%s</code>" % html.escape(m.group(1), quote=False)), text)
    text = re.sub(r"\[([^\]\n]+)\]\((https?://[^\s)]+|mailto:[^\s)]+|tg://[^\s)]+)\)",
                  lambda m: keep('<a href="%s">%s</a>' % (html.escape(m.group(2)), _inline(m.group(1)))), text)
    text = html.escape(text, quote=False)
    for pattern, tag in _INLINE:
        text = pattern.sub(lambda m, t=tag: "<%s>%s</%s>" % (t, m.group(1), t), text)
    return re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], text)


def _table_blocks(header, rows):
    """Stack fields so values wrap naturally in a narrow chat bubble."""
    def cells(line):
        return [c.strip().replace(r"\|", "|") for c in re.split(r"(?<!\\)\|", line.strip()[1:-1])]

    labels = cells(header)
    if not rows:
        title = " · ".join(labels)
        yield _inline(title), title
        return
    for index, row in enumerate(rows):
        if index:
            yield "", ""
        prefix = "%d. " % (index + 1)
        for column, value in enumerate(cells(row)):
            label = labels[column] if column < len(labels) else ""
            if label:
                yield prefix + "<b>%s</b>  %s" % (_inline(label), _inline(value)), prefix + "%s: %s" % (label, value)
            elif value:
                yield prefix + _inline(value), prefix + value
            else:
                continue
            prefix = ""


def _blocks(text):
    """The message cut into blocks that each render alone: a code block, a
    table, a quote, or one line. Each is (html, source)."""
    lines = text.replace("\r\n", "\n").split("\n")
    out, i = [], 0
    counters = {}
    while i < len(lines):
        line = lines[i]
        item = _LIST_ITEM.match(line)
        if item and not _RULE.match(line):
            indent, explicit, content = item.groups()
            depth = len(indent.expandtabs(4))
            counters = {level: count for level, count in counters.items() if level <= depth}
            number = int(explicit) if explicit is not None else counters.get(depth, 0) + 1
            counters[depth] = number
            prefix = "%s%d. " % (indent, number)
            out.append((prefix + _inline(content), prefix + content))
            i += 1
            continue
        if line.strip() and not line.startswith((" ", "\t")):
            counters.clear()
        fence = _FENCE.match(line)
        if fence:
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith(fence.group(1)):
                j += 1
            body = "\n".join(lines[i + 1:j])
            lang = ' class="language-%s"' % fence.group(2) if fence.group(2) else ""
            out.append(("<pre><code%s>%s</code></pre>" % (lang, html.escape(body, quote=False)),
                        "\n".join(lines[i:j + 1])))
            i = j + 1
            continue
        if _TABLE_ROW.match(line) and i + 1 < len(lines) and _TABLE_RULE.match(lines[i + 1]):
            j = i + 2
            while j < len(lines) and _TABLE_ROW.match(lines[j]):
                j += 1
            out.extend(_table_blocks(line, lines[i + 2:j]))
            i = j
            continue
        if _QUOTE.match(line):
            j = i
            while j < len(lines) and _QUOTE.match(lines[j]):
                j += 1
            body = "\n".join(_inline(_QUOTE.match(x).group(1)) for x in lines[i:j])
            out.append(("<blockquote>%s</blockquote>" % body, "\n".join(lines[i:j])))
            i = j
            continue
        if _RULE.match(line):
            out.append(("", line))
        elif _HEADING.match(line):
            out.append(("<b>%s</b>" % _inline(_HEADING.match(line).group(1)), line))
        else:
            out.append((_inline(line), line))
        i += 1
    return out


def format_message(text):
    """The manager's Markdown as Telegram messages: a list of (html, plain)
    pairs, each within Telegram's limit, cut between blocks and never inside
    one. A block too long for one message on its own goes as plain text, in
    pieces."""
    first, _, rest = text.strip("\n").partition("\n")
    title = re.fullmatch(r"\*\*([A-Za-z][A-Za-z ]{0,39} - [^\n]{1,200})\*\*", first)
    rich_prefix = plain_prefix = ""
    if title:
        label = title.group(1)
        rich_prefix = "<b>%s</b>\n\n" % html.escape(label, quote=False)
        plain_prefix = label + "\n\n"
        text = rest
    room = LIMIT - max(len(rich_prefix), len(plain_prefix))
    parts, html_now, plain_now = [], [], []

    def flush():
        if plain_now:
            parts.append((rich_prefix + "\n".join(html_now), plain_prefix + "\n".join(plain_now)))
            html_now.clear()
            plain_now.clear()

    gap = False
    for rendered, source in _blocks(text):
        if not rendered.strip():
            gap = True
            continue
        section = _HEADING.match(source) or re.fullmatch(r"<b>[^<]+</b>", rendered)
        separated = gap or section or _LIST_ITEM.match(source)
        gap = False
        if max(len(rendered), len(source)) > room:
            flush()
            for at in range(0, len(source), room):
                parts.append((None, plain_prefix + source[at:at + room]))
            continue
        separator = "\n" if separated and plain_now else ""
        if max(len("\n".join(html_now + [separator + rendered])), len("\n".join(plain_now + [separator + source]))) > room:
            flush()
            separator = ""
        html_now.append(separator + rendered)
        plain_now.append(separator + source)
    flush()
    if not parts and title:
        return [(rich_prefix.rstrip(), plain_prefix.rstrip())]
    return parts


def _send_one(token, chat_id, text, parse_mode=None, reply_to=None):
    """(message id or None, Telegram's reason when it refused)."""
    form = {"chat_id": chat_id, "text": text, "link_preview_options": json.dumps({"is_disabled": True})}
    if parse_mode:
        form["parse_mode"] = parse_mode
    if reply_to:
        form["reply_parameters"] = json.dumps({"message_id": int(reply_to), "allow_sending_without_reply": True})
    data = urllib.parse.urlencode(form).encode()
    try:
        with _open(_api() + "/bot%s/sendMessage" % token, data=data, timeout=15) as r:
            answer = json.load(r)
        return (answer.get("result") or {}).get("message_id"), None
    except urllib.error.HTTPError as e:
        try:
            why = json.load(e).get("description") or str(e)
        except (OSError, ValueError):
            why = str(e)
        return None, why
    except (OSError, ValueError) as e:
        return None, "Telegram could not be reached (%s)" % e


def send(text, owner_id, state_dir, reply_to=None, skip_parts=0):
    """Send the manager's message, written in Markdown, formatted the way
    Telegram shows it. A part Telegram refuses as formatted goes again as plain
    text. Returns {"ok", "sent", "plain", "error"}: `sent` the message ids,
    `plain` how many parts went unformatted."""
    if os.environ.get("ZUUBA_NO_NOTIFY"):
        return {"ok": False, "sent": [], "plain": 0, "error": "sending is switched off on this machine"}
    token = _token(state_dir)
    if not token:
        return {"ok": False, "sent": [], "plain": 0, "error": "no bot token is saved on this machine"}
    if not owner_id:
        return {"ok": False, "sent": [], "plain": 0, "error": "no phone is paired with this machine's bot"}
    sent, plain = [], 0
    for n, (rendered, source) in enumerate(format_message(text)):
        if n < skip_parts:
            continue
        answer = reply_to if n == 0 else None
        mid, why = (None, "too long to format") if rendered is None else \
            _send_one(token, owner_id, rendered, "HTML", answer)
        if mid is None and rendered is not None and why and why.startswith("Telegram could not be reached"):
            return {"ok": False, "sent": sent, "plain": plain, "error": why}
        if mid is None:
            mid, why = _send_one(token, owner_id, source, None, answer)
            plain += 1
        if mid is None:
            return {"ok": False, "sent": sent, "plain": plain, "error": why}
        sent.append(mid)
    if not sent:
        return {"ok": False, "sent": [], "plain": 0, "error": "the message is empty"}
    return {"ok": True, "sent": sent, "plain": plain, "error": None}
