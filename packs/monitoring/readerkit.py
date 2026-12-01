"""readerkit: what the reader scripts in this pack share.

A reader's script asks one outside tool a question and prints one JSON
document, in the form the pack's README gives under "What every reader
prints". This file is the one home of that form, and of the rules every reader
keeps whatever its tool:

  * a read with no window stops; it never passes every row
  * an empty list of accounts to leave out means "leave out nobody"
  * a secret comes from the environment or from the machine's own access file,
    and never reaches an argument, a working file or anything printed
  * a refusal says which of two faults it was: a sign-in that has run out, or a
    sign-in without the right to read

Exit 0: the answer is in the JSON, and "unread" in it lists what could not be
read. Exit 1: nothing could be read. Exit 2: the read was asked for wrongly.
Standard library only; runs on Python 3.9.

A project that writes its own reader may copy this file beside its script.
"""

import argparse
import datetime as dt
import json
import os
import re
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request

UTC = dt.timezone.utc
_SECRETS = []   # every secret read this run, so that none can be printed


class Stop(Exception):
    """The read cannot go on. `fault` is one word a caller can act on."""

    def __init__(self, fault, error, fix="", status=1):
        Exception.__init__(self, error)
        self.fault, self.error, self.fix, self.status = fault, error, fix, status


# --- what is printed ---------------------------------------------------------

def scrub(text):
    """`text` with every secret read this run taken out."""
    for secret in _SECRETS:
        if secret and secret in text:
            text = text.replace(secret, "<secret>")
    return text


def answer(reader, read, **parts):
    """One answer in the pack's form. Every key is always there, so a caller
    never has to tell "nothing to say" from "forgot to say"."""
    doc = {
        "reader": reader, "read": read, "ok": True,
        "looked-at": {},          # the account, the project, the region, the services
        "missing": [],            # what it expected to find there and did not
        "asked": {},              # the window or the period it was given
        "covered": {},            # what it really covered
        "complete-through": None,  # the last moment or day whose figures are complete
        "left-out": {"given": 0, "done": False, "by": [], "why": "none given"},
        "unread": [],             # {"what", "why"}: what could not be read
        "cannot-tell": [],        # what this tool cannot say, that the read might be taken to cover
        "cost": {"requests": 0, "amount": None, "currency": None, "note": ""},
        "rows": [],
    }
    doc.update(parts)
    return doc


def out(doc, status=0):
    sys.stdout.write(scrub(json.dumps(doc, indent=1)) + "\n")
    sys.exit(status)


def run(reader, main):
    """Run a reader's main(); a Stop becomes the failure every reader prints."""
    read = next((a for a in sys.argv[1:] if not a.startswith("-")), "")
    try:
        main()
    except Stop as stop:
        out({"reader": reader, "read": read, "ok": False, "fault": stop.fault, "error": stop.error,
             "fix": stop.fix, "rows": []}, stop.status)
    except Exception as e:   # a fault in the reader itself is still said in the one form
        out({"reader": reader, "read": read, "ok": False, "fault": "reader-broke",
             "error": "%s: %s" % (type(e).__name__, e), "fix": "This is a fault in the reader, not in what it read.",
             "rows": []}, 1)


class Parser(argparse.ArgumentParser):
    """Bad usage is an answer too: JSON and exit 2, like every other failure."""

    def error(self, message):
        raise Stop("bad-arguments", message, status=2)


# --- time --------------------------------------------------------------------

def now():
    """The present moment. ZUUBA_READER_NOW moves the clock, for tests."""
    fixed = os.environ.get("ZUUBA_READER_NOW")
    return instant(fixed, "ZUUBA_READER_NOW") if fixed else dt.datetime.now(UTC)


def instant(text, name):
    """An exact instant. One with no offset is refused: a window read in the
    wrong time zone returns rows, and they are the wrong rows."""
    if not text or not str(text).strip():
        raise Stop("no-window", "no %s given: a read with no window is not a read" % name, status=2)
    text = str(text).strip()
    try:
        when = dt.datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text)
    except ValueError:
        raise Stop("no-window", "%s is not an instant: %s" % (name, text), status=2)
    if when.tzinfo is None:
        raise Stop("no-window", "%s has no offset (write it with Z or +hh:mm): %s" % (name, text), status=2)
    return when.astimezone(UTC)


def window(start, end):
    start, end = instant(start, "start"), instant(end, "end")
    if not start < end:
        raise Stop("no-window", "the window ends before it starts", status=2)
    return start, end


def day(text, name):
    if not text or not str(text).strip():
        raise Stop("no-window", "no %s given: a read with no period is not a read" % name, status=2)
    try:
        return dt.date.fromisoformat(str(text).strip())
    except ValueError:
        raise Stop("no-window", "%s is not a day (year-month-day): %s" % (name, text), status=2)


def iso(when):
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- the accounts to leave out, and the machine's access file ---------------------

def leave_out(path):
    """The identifiers in a file, one to a line. No file given, or an empty
    one, is an empty list: leave out nobody."""
    if not path:
        return []
    try:
        with open(path) as fh:
            lines = [line.strip() for line in fh]
    except OSError as e:
        raise Stop("bad-arguments", "the list of accounts to leave out cannot be read: %s" % e.strerror, status=2)
    return [line for line in lines if line and not line.startswith("#")]


def setting(name, access_file=None, secret=True, needed=True, fix=""):
    """One value a machine keeps for a reader: from the environment, else from
    the machine's access file (one JSON object, name to value). A secret is
    remembered so that it can never be printed."""
    value = os.environ.get(name, "")
    if not value and access_file and os.path.exists(access_file):
        if os.stat(access_file).st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise Stop("no-access", "the access file can be read by other users of this machine",
                       "Make it readable by its owner only, then run the read again.")
        try:
            with open(access_file) as fh:
                held = json.load(fh)
            value = str(held.get(name) or "") if isinstance(held, dict) else ""
        except (OSError, ValueError):
            raise Stop("no-access", "the access file is not one JSON object of names and values",
                       "Write it as the pack's README shows. Its contents are never printed, here or anywhere.")
    if not value and needed:
        raise Stop("no-access", "%s is not set on this machine" % name, fix)
    if value and secret:
        _SECRETS.append(value)
    return value


# --- a signature ---------------------------------------------------------------

_VOLATILE = (
    (re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[^\s\"',)\]]*"), "<time>"),
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<id>"),
    (re.compile(r"\b0x[0-9a-fA-F]+\b"), "<hex>"),
    (re.compile(r"\b(?=[0-9a-fA-F]*\d)(?=[0-9a-fA-F]*[a-fA-F])[0-9a-fA-F]{16,}\b"), "<id>"),
    (re.compile(r"\b\d{5,}\b"), "<num>"),
)


def signature(message):
    """A message with what changes from line to line taken out: times, ids and
    long numbers. Short numbers stay: a status of 500 is part of what happened."""
    text = " ".join(str(message or "").split())
    for pattern, word in _VOLATILE:
        text = pattern.sub(word, text)
    return text[:200]


def keep_rows(rows, limit, always):
    """At most `limit` rows, biggest first, after every row `always` picks has
    been kept: a crash is never dropped for being rare."""
    kept = [r for r in rows if always(r)]
    rest = sorted((r for r in rows if not always(r)), key=lambda r: -(r.get("count") or 0))
    return kept + rest[:max(0, limit - len(kept))], max(0, len(rest) - max(0, limit - len(kept)))


# --- a tool reached over HTTP ------------------------------------------------------

def fetch(url, token, body=None, tries=2):
    """GET (or POST, with a body) with a bearer token. Returns the status, the
    headers and the parsed JSON (or the text). Asked to wait, it waits once."""
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Authorization": "Bearer " + token, "Accept": "application/json", "User-Agent": "zuuba-reader"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    for attempt in range(tries):
        request = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                status, heads, raw = response.status, response.headers, response.read()
        except urllib.error.HTTPError as e:
            status, heads, raw = e.code, e.headers, e.read()
        except (urllib.error.URLError, OSError) as e:
            raise Stop("unreachable", "the tool could not be reached: %s" % getattr(e, "reason", e))
        if status == 429 and attempt + 1 < tries:
            try:
                time.sleep(min(30.0, float(heads.get("Retry-After") or 1)))
            except ValueError:
                time.sleep(1)
            continue
        text = raw.decode("utf-8", "replace")
        try:
            return status, heads, json.loads(text)
        except ValueError:
            return status, heads, text
    return status, heads, text


def said(payload):
    """What a tool said when it refused, in a line."""
    if isinstance(payload, dict):
        payload = payload.get("detail") or payload.get("error") or payload.get("message") or json.dumps(payload)
    return " ".join(str(payload).split())[:300]


# --- Amazon's command-line client --------------------------------------------------

_SIGNED_OUT = re.compile(r"ExpiredToken|RequestExpired|token (has|is) expired|session .*expired|sso login", re.I)
_NO_SIGN_IN = re.compile(r"Unable to locate credentials|InvalidClientTokenId|UnrecognizedClient|InvalidAccessKeyId|"
                         r"could not be found", re.I)
_NO_REGION = re.compile(r"specify a region", re.I)
_NOT_ALLOWED = re.compile(r"AccessDenied|not authorized|UnauthorizedOperation|NotAuthorized", re.I)
_NOT_THERE = re.compile(r"ResourceNotFound", re.I)


class Aws:
    """Amazon's own command-line client, as it is set up on this machine. The
    reader never opens the client's files: it runs the client and reads what
    it prints."""

    def __init__(self, region=None, access_file=None):
        self.region, self.calls, self.by_service = region, 0, {}
        self.env = dict(os.environ, AWS_PAGER="")
        profile = setting("AWS_PROFILE", access_file, secret=False, needed=False)
        if profile:
            self.env["AWS_PROFILE"] = profile

    def run(self, *args):
        """(what it printed as JSON, None), or (None, a Stop that says why)."""
        cmd = ["aws"] + list(args) + ["--output", "json", "--no-cli-pager"]
        if self.region:
            cmd += ["--region", self.region]
        self.calls += 1
        self.by_service[args[0]] = self.by_service.get(args[0], 0) + 1
        try:
            p = subprocess.run(cmd, env=self.env, capture_output=True, text=True)
        except FileNotFoundError:
            return None, Stop("tool-missing", "Amazon's command-line client is not installed on this machine",
                              "Install it and sign it in, with a sign-in that can only read.")
        if p.returncode == 0:
            try:
                return json.loads(p.stdout or "{}"), None
            except ValueError:
                return None, Stop("failed", "the client printed something that is not JSON")
        err = " ".join((p.stderr or p.stdout or "").split())[:400]
        what = " ".join(args[:2])
        if _SIGNED_OUT.search(err):
            return None, Stop("signed-out", "the sign-in on this machine has run out (%s): %s" % (what, err),
                              "Sign the client in again on this machine. Nothing else needs changing.")
        if _NOT_ALLOWED.search(err):
            return None, Stop("not-allowed", "the sign-in works but may not do this (%s): %s" % (what, err),
                              "Give this sign-in the right to read that the reader's page lists. "
                              "Do not swap in a sign-in that something else uses.")
        if _NOT_THERE.search(err):
            return None, Stop("nothing-there", "the tool has nothing by that name (%s): %s" % (what, err),
                              "Check the region and the names in the profile entry's where.")
        if _NO_REGION.search(err):
            return None, Stop("no-region", "the client was given no region (%s): %s" % (what, err),
                              "Give the reader the region from the profile.")
        if p.returncode == 253 or _NO_SIGN_IN.search(err):
            return None, Stop("no-access", "the client on this machine has no usable sign-in (%s): %s" % (what, err),
                              "Set the client up on this machine, or name its profile in AWS_PROFILE.")
        return None, Stop("failed", "%s failed (exit %d): %s" % (what, p.returncode, err))

    def must(self, *args):
        answer_, stop = self.run(*args)
        if stop:
            raise stop
        return answer_

    def account(self):
        """Who this sign-in is. It needs no right at all, so a refusal here is
        about the sign-in itself, never about what it may read."""
        me = self.must("sts", "get-caller-identity")
        return {"account": me.get("Account"), "signed-in-as": (me.get("Arn") or "").rsplit("/", 1)[-1]}
