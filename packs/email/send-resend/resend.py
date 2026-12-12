#!/usr/bin/env python3
"""resend.py: put an announcement into Resend as a draft, and send it once it is approved.

  python3 resend.py check  --config <file> [--list <id>]
  python3 resend.py draft  --config <file> --package <folder> [--broadcast <id>]
  python3 resend.py send   --config <file> --broadcast <id> --fingerprint <f> --people <n> [--at <when>]
  python3 resend.py status --config <file> --broadcast <id>
  python3 resend.py cancel --config <file> --broadcast <id>

What it keeps, whoever runs it:

  * nothing reaches a customer except through `send`, and `send` goes ahead
    only when the draft the service holds is exactly the one approved (its
    fingerprint) and the list holds no more people than were approved;
  * a fingerprint is only ever printed after a test copy of that exact draft
    was sent to the project's own mailbox, so nothing can be approved untested;
  * a draft that has left the draft state is never sent again;
  * an outcome it could not learn is said as "may have gone", never retried;
  * the opt-out link and the sender's postal address are in every draft, and
    replies go to a mailbox a person reads;
  * the list of people is counted on this machine and never printed or kept;
  * the key comes from the environment or the machine's access file and is
    never an argument, never written, never printed.

Prints one JSON document. Exit 0: done. Exit 3: refused, nothing changed.
Exit 1: failed, or the outcome is not known. Exit 2: asked for wrongly.
Standard library only; runs on Python 3.9.
"""

import argparse
import hashlib
import html
import json
import os
import re
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.resend.com"
KEY_NAME = "ZUUBA_RESEND_KEY"
SENT_STATES = ("queued", "scheduled", "sent")
MARKERS = re.compile(r"\[\[([a-z-]+)(?:\|([^\]]*))?\]\]")
KNOWN_MARKERS = ("first-name", "opt-out-link", "postal-address")
ADDRESS = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
NO_REPLY = re.compile(r"^(no-?reply|do-?not-?reply|bounce)", re.I)
_SECRETS = []


class Stop(Exception):
    def __init__(self, fault, error, fix="", status=3, **more):
        Exception.__init__(self, error)
        self.fault, self.error, self.fix, self.status, self.more = fault, error, fix, status, more


def scrub(text):
    for secret in _SECRETS:
        if secret:
            text = text.replace(secret, "<secret>")
    return text


def out(doc, status):
    sys.stdout.write(scrub(json.dumps(doc, indent=1, ensure_ascii=False)) + "\n")
    sys.exit(status)


# --- the project's file, and the machine's access -------------------------------

def load_config(path):
    try:
        with open(path) as fh:
            cfg = json.load(fh)
    except (OSError, ValueError) as e:
        raise Stop("bad-config", "the configuration cannot be read: %s" % e, status=2)
    if not isinstance(cfg, dict):
        raise Stop("bad-config", "the configuration is not one JSON object", status=2)
    known = {"project", "service", "from", "reply_to", "list", "postal_address", "test_to"}
    errors = ["%s: not a setting this pack knows" % k for k in sorted(set(cfg) - known)]
    for k in ("project", "from", "reply_to", "list", "postal_address"):
        if not isinstance(cfg.get(k), str) or not cfg[k].strip():
            errors.append("%s: needed" % k)
    if cfg.get("service", "resend") != "resend":
        errors.append("service: this tool sends with resend only")
    if not isinstance(cfg.get("test_to", []), list):
        errors.append("test_to: a list of addresses")
    if errors:
        raise Stop("bad-config", "; ".join(errors), "Mend the configuration; nothing was asked of the service.", status=2)
    return cfg


def bare(address):
    m = re.search(r"<([^>]+)>", address)
    return (m.group(1) if m else address).strip().lower()


def domain_of(address):
    return bare(address).rsplit("@", 1)[-1]


def key(cfg):
    value = os.environ.get(KEY_NAME, "")
    path = os.environ.get("ZUUBA_EMAIL_ACCESS") or os.path.join(
        os.path.expanduser("~"), ".zuuba", cfg["project"], "email.env")
    if not value and os.path.isfile(path):
        if os.stat(path).st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise Stop("no-access", "the access file can be read by other users of this machine",
                       "Make it readable by its owner only.", status=1)
        with open(path) as fh:
            for line in fh:
                name, _, v = line.strip().partition("=")
                if name.strip() == KEY_NAME:
                    value = v.strip().strip('"').strip("'")
    if not value:
        raise Stop("no-access", "%s is not set on this machine" % KEY_NAME,
                   "The user puts the key in the machine's access file; never in a message.", status=1)
    _SECRETS.append(value)
    return value


def base():
    url = os.environ.get("ZUUBA_RESEND_API", API).rstrip("/")
    host = urllib.parse.urlparse(url)
    if url != API and not (host.scheme == "http" and host.hostname in ("127.0.0.1", "localhost", "::1")):
        raise Stop("bad-address", "a stand-in for the service must be on this machine's loopback address", status=2)
    return url


# --- the service ---------------------------------------------------------------

class Service:
    """Every call to the service goes through here. CALLS is the whole list."""

    CALLS = {("GET", "domains"), ("GET", "segments"), ("GET", "contacts"), ("GET", "broadcasts"),
             ("POST", "broadcasts"), ("PATCH", "broadcasts"), ("POST", "broadcasts/send"),
             ("POST", "broadcasts/cancel"), ("POST", "emails")}

    def __init__(self, cfg):
        self.token, self.url = key(cfg), base()

    def call(self, method, path, body=None, kind=None, idempotency=None):
        parts = path.split("?")[0].strip("/").split("/")
        kind = kind or parts[0]
        if (method, kind) not in self.CALLS:
            raise Stop("not-allowed-here", "this tool does not make that call: %s %s" % (method, kind), status=1)
        headers = {"Authorization": "Bearer " + self.token, "Accept": "application/json",
                   "User-Agent": "zuuba-email-pack"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if idempotency:
            headers["Idempotency-Key"] = idempotency
        for attempt in range(3):
            req = urllib.request.Request(self.url + "/" + path.strip("/"), data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    status, raw = r.status, r.read()
            except urllib.error.HTTPError as e:
                status, raw = e.code, e.read()
            except (urllib.error.URLError, OSError) as e:
                raise Unreached(str(getattr(e, "reason", e)))
            # Asked to slow down: wait and ask again, but only for a call that
            # changes nothing or that cannot be counted twice.
            if status == 429 and attempt < 2 and (method == "GET" or idempotency):
                time.sleep(float(os.environ.get("ZUUBA_EMAIL_WAIT", "1")))
                continue
            break
        try:
            doc = json.loads(raw.decode("utf-8", "replace") or "{}")
        except ValueError:
            doc = {"message": raw.decode("utf-8", "replace")[:300]}
        return status, doc

    def get(self, path, what):
        try:
            status, doc = self.call("GET", path)
        except Unreached as e:
            raise Stop("unreachable", "the service could not be reached: %s" % e, status=1)
        if status == 404:
            raise Stop("not-found", "%s does not exist in the service" % what)
        if status in (401, 403):
            raise Stop("refused", "the service refused the key: %s" % said(doc),
                       "The key may be withdrawn, or may lack the right for this; never borrow another key.", status=1)
        if status >= 300:
            raise Stop("service-error", "the service answered %d: %s" % (status, said(doc)), status=1)
        return doc


class Unreached(Exception):
    pass


def said(doc):
    if isinstance(doc, dict):
        return " ".join(str(doc.get("message") or doc.get("name") or doc).split())[:300]
    return str(doc)[:300]


# --- checks that ask the service -------------------------------------------------

def check_addresses(cfg):
    sender, reply = bare(cfg["from"]), bare(cfg["reply_to"])
    if reply == sender:
        raise Stop("reply-to", "replies would go to the sending address, which nobody reads",
                   "Set reply_to to a mailbox a person reads: replies are how people opt out.")
    if NO_REPLY.match(reply.split("@")[0]):
        raise Stop("reply-to", "the reply address looks like one nobody reads", "Set reply_to to a mailbox a person reads.")
    if domain_of(reply) == domain_of(sender):
        raise Stop("reply-to", "the reply address is on the sending domain, which only sends",
                   "Announcements go out from a sub-domain kept for them; replies go to a mailbox on another domain.")


def check_domain(svc, cfg):
    want = domain_of(cfg["from"])
    doc = svc.get("domains", "the list of domains")
    for d in doc.get("data", []):
        if str(d.get("name", "")).lower() == want:
            if d.get("status") != "verified":
                raise Stop("domain", "the sending domain %s is %s, not verified" % (want, d.get("status")),
                           "Its records must be put right in the domain's settings first.")
            return want
    raise Stop("domain", "the sending domain %s is not in the service" % want)


def count_people(svc, segment):
    """How many on the list would receive it, and how many have opted out.
    The addresses pass through memory only: never printed, never kept."""
    people = unsubscribed = 0
    after = None
    for _ in range(10000):
        q = {"segment_id": segment, "limit": "100"}
        if after:
            q["after"] = after
        doc = svc.get("contacts?" + urllib.parse.urlencode(q), "the list's contacts")
        rows = doc.get("data") or []
        for row in rows:
            if row.get("unsubscribed"):
                unsubscribed += 1
            else:
                people += 1
        if not doc.get("has_more") or not rows:
            return people, unsubscribed
        after = rows[-1].get("id")
    raise Stop("too-many", "the list could not be counted to its end", status=1)


def check_list(svc, segment):
    seg = svc.get("segments/" + urllib.parse.quote(segment), "the list " + segment)
    people, unsubscribed = count_people(svc, segment)
    return {"id": segment, "name": seg.get("name"), "people": people, "opted-out": unsubscribed}


# --- the package ------------------------------------------------------------------

def read_package(folder, cfg):
    def text(name, needed):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            if needed:
                raise Stop("bad-package", "the package has no %s" % name)
            return None
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    try:
        meta = json.loads(text("announcement.json", True))
    except ValueError:
        raise Stop("bad-package", "announcement.json is not JSON")
    body, plain = text("email.html", True), text("email.txt", False)
    problems = []
    for k in ("name", "subject"):
        if not str(meta.get(k, "")).strip():
            problems.append("announcement.json has no %s" % k)
    for words, where in ((body, "email.html"), (plain, "email.txt")):
        if words is None:
            continue
        found = [m.group(1) for m in MARKERS.finditer(words)]
        for unknown in sorted(set(found) - set(KNOWN_MARKERS)):
            problems.append("%s has a marker this pack does not know: %s" % (where, unknown))
        for must in ("opt-out-link", "postal-address"):
            if must not in found:
                problems.append("%s has no [[%s]]" % (where, must))
        allowed = {bare(cfg["from"]), bare(cfg["reply_to"])}
        for m in ADDRESS.finditer(MARKERS.sub("", words)):
            if m.group(0).lower() not in allowed:
                problems.append("%s holds an email address that is not the sender's or the reply address" % where)
                break
    for link in re.findall(r"(?:href|src)\s*=\s*[\"']([^\"']*)[\"']", body, re.I):
        if link.startswith("[[opt-out-link"):
            continue
        if not link.lower().startswith(("https://", "mailto:")):
            problems.append("email.html has a link or picture that is not at a public https address: %s" % link[:80])
    visible = re.sub(r"(?s)<head.*?</head>|<[^>]+>", " ", body)
    if re.search(r"https?://", visible):
        problems.append("email.html shows a web address as text; every link is words that say what it does")
    if problems:
        raise Stop("bad-package", "; ".join(problems), "Mend the draft; nothing was asked of the service.")
    return meta, body, plain


def fill(words, cfg, is_html):
    """The neutral markers of a package, in the service's own words."""
    if words is None:
        return None

    def one(m):
        name, fallback = m.group(1), (m.group(2) or "there")
        if name == "first-name":
            return "{{{contact.first_name|%s}}}" % fallback
        if name == "opt-out-link":
            return "{{{RESEND_UNSUBSCRIBE_URL}}}"
        return html.escape(cfg["postal_address"]) if is_html else cfg["postal_address"]
    return MARKERS.sub(one, words)


def unfill_for_test(words, cfg):
    """A test copy of what the service holds: its placeholders filled the way a
    reader with no first name on record would see them."""
    if not words:
        return words
    words = re.sub(r"\{\{\{contact\.first_name\|([^}]*)\}\}\}", lambda m: m.group(1), words)
    return words.replace("{{{RESEND_UNSUBSCRIBE_URL}}}", "mailto:%s?subject=Unsubscribe" % bare(cfg["reply_to"]))


def fingerprint(b):
    """What the approval is of: the words, who it is from, where replies go, and the list."""
    reply = b.get("reply_to")
    reply = sorted(x.lower() for x in (reply if isinstance(reply, list) else [reply] if reply else []))
    held = {"from": b.get("from"), "reply_to": reply, "subject": b.get("subject"), "html": b.get("html"),
            "text": b.get("text"), "list": b.get("segment_id") or b.get("audience_id")}
    return hashlib.sha256(json.dumps(held, sort_keys=True).encode()).hexdigest()[:16]


# --- the commands -------------------------------------------------------------------

def cmd_check(cfg, args):
    check_addresses(cfg)
    svc = Service(cfg)
    domain = check_domain(svc, cfg)
    lst = check_list(svc, args.list or cfg["list"])
    if lst["people"] == 0:
        raise Stop("empty-list", "nobody on the list would receive it", list=lst)
    return 0, {"ok": True, "domain": domain, "list": lst}


def cmd_draft(cfg, args):
    check_addresses(cfg)
    meta, body, plain = read_package(args.package, cfg)
    svc = Service(cfg)
    domain = check_domain(svc, cfg)
    segment = str(meta.get("list") or cfg["list"])
    lst = check_list(svc, segment)
    if lst["people"] == 0:
        raise Stop("empty-list", "nobody on the list would receive it", list=lst)
    fields = {"name": meta["name"], "from": cfg["from"], "reply_to": cfg["reply_to"], "subject": meta["subject"],
              "html": fill(body, cfg, True), "segment_id": segment}
    if plain is not None:
        fields["text"] = fill(plain, cfg, False)
    changed = "nothing yet"
    try:
        if args.broadcast:
            held = svc.get("broadcasts/" + args.broadcast, "the draft " + args.broadcast)
            if held.get("status") != "draft":
                raise Stop("not-a-draft", "that broadcast is %s; only a draft can be changed" % held.get("status"))
            status, doc = svc.call("PATCH", "broadcasts/" + args.broadcast, fields)
            ident = args.broadcast
        else:
            status, doc = svc.call("POST", "broadcasts", dict(fields, send=False))
            ident = doc.get("id") if isinstance(doc, dict) else None
        if status >= 300 or not ident:
            raise Stop("service-error", "the service would not take the draft: %s" % said(doc), status=1)
        changed = "the draft %s is in the service" % ident
        held = svc.get("broadcasts/" + ident, "the draft just made")
        if held.get("status") != "draft":
            raise Stop("not-a-draft", "the service holds it as %s, not as a draft" % held.get("status"), status=1,
                       broadcast=ident)
        fp = fingerprint(held)
        to = [bare(cfg["reply_to"])] + [bare(a) for a in cfg.get("test_to", []) if bare(a) != bare(cfg["reply_to"])]
        test = {"from": held["from"], "to": to, "subject": held["subject"],
                "html": unfill_for_test(held.get("html"), cfg), "reply_to": cfg["reply_to"]}
        if held.get("text"):
            test["text"] = unfill_for_test(held["text"], cfg)
        try:
            status, doc = svc.call("POST", "emails", test, idempotency="zuuba-test-%s-%s" % (ident, fp))
        except Unreached as e:
            raise Stop("test-unknown", "the test copy may or may not have gone: %s" % e, status=1, broadcast=ident)
        if status >= 300:
            raise Stop("test-failed", "the service refused the test copy: %s" % said(doc), status=1, broadcast=ident)
    except Unreached as e:
        raise Stop("unreachable", "the service could not be reached (%s); %s" % (e, changed), status=1)
    return 0, {"ok": True, "broadcast": ident, "fingerprint": fp, "status": "draft", "domain": domain, "list": lst,
               "subject": held["subject"], "from": held["from"], "test-copy-to": to}


def cmd_send(cfg, args):
    svc = Service(cfg)
    held = svc.get("broadcasts/" + args.broadcast, "the draft " + args.broadcast)
    if held.get("status") != "draft":
        raise Stop("not-a-draft", "that broadcast is %s; it is never sent again" % held.get("status"),
                   "Nothing was sent now. Ask the service for its status; never make a new draft to send it again.")
    fp = fingerprint(held)
    if fp != args.fingerprint:
        raise Stop("not-what-was-approved", "the draft has changed since it was approved (%s, approved %s)"
                   % (fp, args.fingerprint), "It goes back to the approver with a new test copy.")
    segment = held.get("segment_id") or held.get("audience_id")
    people, _ = count_people(svc, segment)
    if people > args.people:
        raise Stop("more-people", "the list now holds %d people; %d were approved" % (people, args.people),
                   "The approver is asked again, with the new number.")
    if people == 0:
        raise Stop("empty-list", "nobody on the list would receive it")
    body = {"scheduled_at": args.at} if args.at else {}
    try:
        status, doc = svc.call("POST", "broadcasts/%s/send" % args.broadcast, body, kind="broadcasts/send")
    except Unreached as e:
        raise Stop("may-have-gone", "the service did not answer the send: %s" % e,
                   "Treat it as sent. Ask for its status later; never send it again.", status=1)
    if status >= 500:
        raise Stop("may-have-gone", "the service answered %d to the send: %s" % (status, said(doc)),
                   "Treat it as sent. Ask for its status later; never send it again.", status=1)
    if status >= 300:
        raise Stop("refused", "the service refused the send: %s" % said(doc))
    try:
        now = svc.get("broadcasts/" + args.broadcast, "the broadcast just sent").get("status")
    except Stop:
        now = None
    if now not in SENT_STATES:
        raise Stop("may-have-gone", "the service took the send but holds it as %s" % now,
                   "Treat it as sent. Ask for its status later; never send it again.", status=1)
    return 0, {"ok": True, "broadcast": args.broadcast, "status": now, "people": people, "fingerprint": fp}


def cmd_status(cfg, args):
    held = Service(cfg).get("broadcasts/" + args.broadcast, "the broadcast " + args.broadcast)
    # No fingerprint here: one is printed only by draft, after a test copy of it went out.
    return 0, {"ok": True, "broadcast": args.broadcast, "status": held.get("status"),
               "scheduled-at": held.get("scheduled_at"), "sent-at": held.get("sent_at")}


def cmd_cancel(cfg, args):
    svc = Service(cfg)
    held = svc.get("broadcasts/" + args.broadcast, "the broadcast " + args.broadcast)
    if held.get("status") not in ("scheduled", "queued"):
        raise Stop("cannot-cancel", "that broadcast is %s; only one that is scheduled or queued can be stopped"
                   % held.get("status"))
    try:
        status, doc = svc.call("POST", "broadcasts/%s/cancel" % args.broadcast, {}, kind="broadcasts/cancel")
    except Unreached as e:
        raise Stop("unreachable", "the service did not answer: %s" % e, status=1)
    if status >= 300:
        raise Stop("refused", "the service refused: %s" % said(doc), status=1)
    now = svc.get("broadcasts/" + args.broadcast, "the broadcast").get("status")
    return 0, {"ok": True, "broadcast": args.broadcast, "was": held.get("status"), "status": now,
               "note": "a queued broadcast stops only for those not yet sent; what went cannot be recalled"}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Stop("bad-arguments", message, status=2)


def main(argv):
    p = Parser(prog="resend.py")
    sub = p.add_subparsers(dest="cmd", parser_class=Parser)
    for name in ("check", "draft", "send", "status", "cancel"):
        s = sub.add_parser(name)
        s.add_argument("--config", required=True)
        if name == "check":
            s.add_argument("--list")
        if name == "draft":
            s.add_argument("--package", required=True)
        if name in ("draft", "send", "status", "cancel"):
            s.add_argument("--broadcast", required=(name != "draft"))
        if name == "send":
            s.add_argument("--fingerprint", required=True)
            s.add_argument("--people", required=True, type=int)
            s.add_argument("--at")
    args = p.parse_args(argv)
    if not args.cmd:
        raise Stop("bad-arguments", "say which: check, draft, send, status or cancel", status=2)
    cfg = load_config(args.config)
    return {"check": cmd_check, "draft": cmd_draft, "send": cmd_send, "status": cmd_status,
            "cancel": cmd_cancel}[args.cmd](cfg, args)


if __name__ == "__main__":
    command = next((a for a in sys.argv[1:] if not a.startswith("-")), "")
    try:
        code, doc = main(sys.argv[1:])
        out(dict({"command": command}, **doc), code)
    except Stop as s:
        out(dict({"command": command, "ok": False, "fault": s.fault, "error": s.error, "fix": s.fix}, **s.more), s.status)
    except Exception as e:   # a fault in the tool itself is still said in the one form
        out({"command": command, "ok": False, "fault": "tool-broke", "error": "%s: %s" % (type(e).__name__, e),
             "fix": "This is a fault in the tool. Treat any send as may-have-gone."}, 1)
