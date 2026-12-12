#!/usr/bin/env python3
"""stores: ask the two app stores what they hold, and send a build for review.

  verify  [--ios --version V --build N] [--android --version-code N]
          Ask each store whether this exact build is in its review queue or
          past it. It writes nothing. Last line per platform, and the exit
          status:
            SENT <platform> ...: the store says <state>      0  (every platform asked about)
            NOT SENT <platform> ...: <why>                   3
            COULD NOT ASK <platform>: <why>                  1  neither a yes nor a no
  next-version --version V
          The lowest version at or above V that the App Store will still take
          a submission for. Prints it and nothing else.

A build is reported as sent only when the store itself said so. The App Store
is asked through the App Store Connect API, Google Play through the Play
Developer API. The keys are read from files whose places are in the
environment (README.md); a key is never an argument and never printed.
"""

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mobile as m  # noqa: E402
from mobile import Failure, Refusal, g, say  # noqa: E402

APPLE = "https://api.appstoreconnect.apple.com"
GOOGLE = "https://androidpublisher.googleapis.com/androidpublisher/v3"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"

# The stores' own limits (stores.md says where each was read).
WHATS_NEW_CHARACTERS, REVIEW_NOTES_BYTES, PLAY_NOTES_CHARACTERS = 4000, 4000, 500

# App Store version states. A version in one of the first set was never sent,
# or came back out of the queue: it can still be filled in and sent.
# READY_FOR_REVIEW is in it on purpose: the version was put into a submission
# that was never sent, and it must be finished, not stepped over, because an
# app has one such open submission at a time.
# WAITING_FOR_REVIEW is not: a version enters it the moment it is sent.
OPEN = {"PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "REJECTED", "METADATA_REJECTED", "INVALID_BINARY", "READY_FOR_REVIEW"}
SENT = {"WAITING_FOR_REVIEW", "IN_REVIEW", "PENDING_DEVELOPER_RELEASE", "PENDING_APPLE_RELEASE", "ACCEPTED",
        "WAITING_FOR_EXPORT_COMPLIANCE", "PROCESSING_FOR_DISTRIBUTION", "READY_FOR_DISTRIBUTION",
        "PROCESSING_FOR_APP_STORE", "READY_FOR_SALE", "PREORDER_READY_FOR_SALE"}
PLAY_SENT = {"RELEASE_LIFECYCLE_STATE_IN_REVIEW": "in review",
             "RELEASE_LIFECYCLE_STATE_APPROVED_NOT_PUBLISHED": "approved, and waiting for you to publish it in the store's console",
             "RELEASE_LIFECYCLE_STATE_PUBLISHED": "published"}
PLAY_NOT_SENT = {"RELEASE_LIFECYCLE_STATE_DRAFT": "it is a draft",
                 "RELEASE_LIFECYCLE_STATE_NOT_SENT_FOR_REVIEW": "it waits for someone to send it for review in the store's console",
                 "RELEASE_LIFECYCLE_STATE_NOT_APPROVED": "the store rejected it"}


def endpoint(name, real):
    """Where a store is. The override exists for tests and takes only a
    stand-in on this machine, so that a key can never be sent elsewhere."""
    other = os.environ.get("ZUUBA_GOLIVE_TEST_" + name)
    if not other:
        return real
    if not re.match(r"^http://127\.0\.0\.1:\d+(/|$)", other):
        raise Refusal("ZUUBA_GOLIVE_TEST_%s must be a stand-in on this machine" % name)
    return other.rstrip("/")


def retry_waits():
    raw = os.environ.get("ZUUBA_GOLIVE_TEST_RETRY_SECONDS")
    return [float(x) for x in raw.split(",")] if raw else [2, 6, 18]


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def sign(text, key_file=None, key_text=None):
    """Sign with openssl: the standard library cannot. A key held as text is
    handed over through a pipe, so it is never an argument and never a file."""
    extra = {}
    if key_text is not None:
        r, w = os.pipe()
        os.write(w, key_text.encode())
        os.close(w)
        key_file, extra = "/dev/fd/%d" % r, {"pass_fds": [r]}
    try:
        p = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key_file], input=text.encode(), capture_output=True, **extra)
    except FileNotFoundError:
        raise Failure("openssl is not installed on this machine")
    finally:
        if key_text is not None:
            os.close(r)
    if p.returncode != 0 or not p.stdout:
        raise Failure("the key could not sign the request (openssl exit %d): is it the right kind of key?" % p.returncode)
    return p.stdout


def der_to_raw(der):
    """An ECDSA signature as openssl writes it (DER) turned into what a web
    token carries: R then S, 32 bytes each."""
    try:
        if der[0] != 0x30:
            raise ValueError
        i = 2 + (der[1] & 0x7F if der[1] & 0x80 else 0)
        parts = []
        for _ in range(2):
            if der[i] != 0x02:
                raise ValueError
            size = der[i + 1]
            parts.append(der[i + 2:i + 2 + size].lstrip(b"\x00").rjust(32, b"\x00"))
            i += 2 + size
        if any(len(x) != 32 for x in parts):
            raise ValueError
        return parts[0] + parts[1]
    except (IndexError, ValueError):
        raise Failure("the signature is not the kind the App Store takes: the key must be the store's own .p8 key")


def web_token(header, claims, raw_signature, **key):
    text = "%s.%s" % (b64url(json.dumps(header, separators=(",", ":")).encode()), b64url(json.dumps(claims, separators=(",", ":")).encode()))
    signed = sign(text, **key)
    return "%s.%s" % (text, b64url(der_to_raw(signed) if raw_signature else signed))


class Http:
    """One store's interface. A read always goes out. A write goes out only
    when the run is not a dry one."""

    def __init__(self, name, base, bearer, dry, hint=None):
        self.name, self.base, self.bearer, self.dry = name, base, bearer, dry
        self.hint = hint or (lambda status, data: "")

    def refused(self, status, data):
        """The store's own words, and what the user can do about a refusal."""
        extra = self.hint(status, data)
        return problem(data) + (". " + extra if extra else "")

    def call(self, method, path, body=None):
        url = path if path.startswith("http") else self.base + path
        waits = retry_waits()
        for attempt in range(len(waits) + 1):
            req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Authorization": "Bearer " + self.bearer(), "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    status, text = resp.status, resp.read().decode()
            except urllib.error.HTTPError as err:
                status, text = err.code, err.read().decode(errors="replace")
            except (urllib.error.URLError, OSError) as err:
                raise Failure("%s could not be reached (%s)" % (self.name, type(err).__name__))
            # The stores answer 429 and 5xx when busy. Every call made here is safe to make again.
            if status in (429, 500, 502, 503, 504) and attempt < len(waits):
                say("%s answered %d to %s; trying again" % (self.name, status, method))
                time.sleep(waits[attempt])
                continue
            try:
                return status, (json.loads(text) if text.strip() else None)
            except ValueError:
                return status, {"raw": text[:300]}

    def get(self, path, tolerant=False):
        status, data = self.call("GET", path)
        if status >= 300 and not tolerant:
            raise Failure("%s: GET %s answered %d: %s" % (self.name, path.split("?")[0], status, self.refused(status, data)))
        return status, data

    def write(self, what, method, path, body=None, tolerant=False):
        if self.dry:
            say("would: %s" % what)
            return 0, None
        say("now: %s" % what)
        status, data = self.call(method, path, body)
        if status >= 300 and not tolerant:
            raise Failure("%s: %s (%s %s) answered %d: %s" % (self.name, what, method, path.split("?")[0], status, self.refused(status, data)))
        return status, data


def problem(data):
    """A store's own words for what went wrong."""
    if isinstance(data, dict) and isinstance(data.get("errors"), list):
        return " | ".join("%s: %s" % (e.get("code"), e.get("detail") or e.get("title")) for e in data["errors"])
    if isinstance(data, dict) and isinstance(data.get("error"), dict):
        return "%s: %s" % (data["error"].get("status"), data["error"].get("message"))
    return json.dumps(data)[:300]


def key_place(name):
    path = os.environ.get(name)
    if not path:
        raise Refusal("%s is not set: it says where this machine keeps the key (README.md, \"Access\")" % name)
    if not os.path.isfile(path):
        raise Refusal("%s names a file that is not there" % name)
    return path


# --- the App Store ----------------------------------------------------------

class AppStore:
    def __init__(self, ios, dry=False):
        self.app, self.locale = ios["app_id"], ios["locale"]
        self._token, self._made = None, 0
        self.http = Http("the App Store", endpoint("APPLE", APPLE), self.token, dry, self.hint)
        self.dry = dry

    @staticmethod
    def hint(status, data):
        if status == 403 and "AGREEMENT" in problem(data).upper():
            return ("An agreement in App Store Connect waits for the account holder. Every request fails until they accept it, "
                    "and access can come and go for a minute after: ask again, twice, before carrying on")
        if status == 401:
            return ("The store refused the key %s. The user checks in App Store Connect that it is still active and has a role "
                    "that may manage this app" % (os.environ.get("EXPO_ASC_KEY_ID") or "(none named)"))
        return ""

    def token(self):
        # The store refuses a token that lives longer than 20 minutes, and a wait
        # for a build can outlast one token: make a new one every five minutes.
        if self._token is None or time.time() - self._made > 300:
            key = key_place("EXPO_ASC_API_KEY_PATH")
            for name in ("EXPO_ASC_KEY_ID", "EXPO_ASC_ISSUER_ID"):
                if not os.environ.get(name):
                    raise Refusal("%s is not set (README.md, \"Access\")" % name)
            now = int(time.time())
            self._token = web_token({"alg": "ES256", "kid": os.environ["EXPO_ASC_KEY_ID"], "typ": "JWT"},
                                    {"iss": os.environ["EXPO_ASC_ISSUER_ID"], "iat": now, "exp": now + 600,
                                     "aud": "appstoreconnect-v1"}, True, key_file=key)
            self._made = time.time()
        return self._token

    @staticmethod
    def state(row):
        attrs = row.get("attributes") or {}
        return attrs.get("appVersionState") or attrs.get("appStoreState") or "UNKNOWN"

    def versions(self, version):
        q = urllib.parse.urlencode({"filter[versionString]": version, "filter[platform]": "IOS", "limit": "10"})
        return (self.http.get("/v1/apps/%s/appStoreVersions?%s" % (self.app, q))[1] or {}).get("data") or []

    def next_version(self, version):
        """The lowest version at or above this one that can still be sent."""
        for _ in range(50):
            rows = self.versions(version)
            if not rows or any(self.state(r) in OPEN for r in rows):
                return version
            say("version %s is %s at the store: spent" % (version, self.state(rows[0])))
            parts = (version.split(".") + ["0", "0"])[:max(3, len(version.split(".")))]
            if not parts[-1].isdigit():
                raise Failure("cannot work out the version after %s" % version)
            version = ".".join(parts[:-1] + [str(int(parts[-1]) + 1)])
        raise Failure("no free version was found within 50 of the one asked about")

    def build(self, version, number):
        q = urllib.parse.urlencode({"filter[app]": self.app, "filter[version]": str(number),
                                    "filter[preReleaseVersion.version]": version, "limit": "5"})
        return ((self.http.get("/v1/builds?" + q)[1] or {}).get("data") or [None])[0]

    def wait_for_build(self, version, number):
        """An uploaded build is not usable until the store has processed it."""
        limit = time.time() + float(os.environ.get("ZUUBA_GOLIVE_TEST_MINUTES") or 30) * 60
        seen = None
        while True:
            row = self.build(version, number)
            state = (row.get("attributes") or {}).get("processingState") if row else "not there yet"
            if state != seen:
                say("the store's copy of build %s (%s): %s" % (number, version, state))
                seen = state
            if state == "VALID":
                return row
            if state in ("FAILED", "INVALID"):
                raise Failure("the store could not process build %s: %s" % (number, state))
            if time.time() > limit:
                raise Failure("the store was still processing build %s after 30 minutes: run this stage again later" % number)
            time.sleep(g.poll_seconds(30))

    def send(self, version, number, whats_new, review_notes):
        """Send one uploaded build for review. Safe to run again after it
        stopped halfway: each step looks before it writes, and a write the
        store already holds is not made twice."""
        h = self.http
        if self.dry:
            there = [self.state(r) for r in self.versions(version)]
            say("would: wait for the store to process build %s, then %s version %s, attach the build, set the notes, "
                "and send it for review through the app's one open submission"
                % (number, "finish" if any(s in OPEN for s in there) else "create", version))
            return
        build = self.wait_for_build(version, number)
        row = next((r for r in self.versions(version) if self.state(r) in OPEN), None)
        if row is None:
            _, made = h.write("create version %s at the store" % version, "POST", "/v1/appStoreVersions", {"data": {
                "type": "appStoreVersions", "attributes": {"platform": "IOS", "versionString": version},
                "relationships": {"app": {"data": {"type": "apps", "id": self.app}}}}})
            if made is None:
                say("would: attach build %s, set the notes, and send the version for review" % number)
                return
            row = made["data"]
        vid = row["id"]
        status, has = h.get("/v1/appStoreVersions/%s/relationships/build" % vid, tolerant=True)
        if not (status < 300 and ((has or {}).get("data") or {}).get("id") == build["id"]):
            h.write("attach build %s to version %s" % (number, version), "PATCH",
                    "/v1/appStoreVersions/%s/relationships/build" % vid, {"data": {"type": "builds", "id": build["id"]}})
        locs = (h.get("/v1/appStoreVersions/%s/appStoreVersionLocalizations" % vid)[1] or {}).get("data") or []
        loc = next((x for x in locs if x["attributes"].get("locale") == self.locale), locs[0] if locs else None)
        if loc is None:
            raise Failure("version %s has no text in any language at the store: finish it there" % version)
        if whats_new and loc["attributes"].get("whatsNew") != whats_new:
            h.write("set what is new for %s" % loc["attributes"].get("locale"), "PATCH", "/v1/appStoreVersionLocalizations/" + loc["id"],
                    {"data": {"type": "appStoreVersionLocalizations", "id": loc["id"], "attributes": {"whatsNew": whats_new}}})
        if review_notes:
            status, detail = h.get("/v1/appStoreVersions/%s/appStoreReviewDetail" % vid, tolerant=True)
            detail = (detail or {}).get("data") if status < 300 else None
            if not detail:
                h.write("write the notes for the reviewer", "POST", "/v1/appStoreReviewDetails", {"data": {
                    "type": "appStoreReviewDetails", "attributes": {"notes": review_notes},
                    "relationships": {"appStoreVersion": {"data": {"type": "appStoreVersions", "id": vid}}}}})
            elif (detail.get("attributes") or {}).get("notes") != review_notes:
                h.write("change the notes for the reviewer", "PATCH", "/v1/appStoreReviewDetails/" + detail["id"],
                        {"data": {"type": "appStoreReviewDetails", "id": detail["id"], "attributes": {"notes": review_notes}}})
        # An app has one open submission at a time: use it, never make a second.
        q = urllib.parse.urlencode({"filter[app]": self.app, "filter[platform]": "IOS", "filter[state]": "READY_FOR_REVIEW", "limit": "1"})
        sub = ((h.get("/v1/reviewSubmissions?" + q)[1] or {}).get("data") or [None])[0]
        if sub is None:
            _, made = h.write("open a submission for review", "POST", "/v1/reviewSubmissions", {"data": {
                "type": "reviewSubmissions", "attributes": {"platform": "IOS"},
                "relationships": {"app": {"data": {"type": "apps", "id": self.app}}}}})
            if made is None:
                say("would: put version %s into it and send it" % version)
                return
            sub = made["data"]
        status, data = h.write("put version %s into the submission" % version, "POST", "/v1/reviewSubmissionItems", {"data": {
            "type": "reviewSubmissionItems", "relationships": {
                "reviewSubmission": {"data": {"type": "reviewSubmissions", "id": sub["id"]}},
                "appStoreVersion": {"data": {"type": "appStoreVersions", "id": vid}}}}}, tolerant=True)
        # An earlier run may have put it in already. The store's words for that
        # have not been seen; this pattern is a guess (stores.md).
        if status >= 300 and not re.search(r"already|exists|duplicate|associated", problem(data), re.I):
            raise Failure("the store would not take version %s into the submission (%d): %s" % (version, status, problem(data)))
        h.write("send the submission for review", "PATCH", "/v1/reviewSubmissions/" + sub["id"],
                {"data": {"type": "reviewSubmissions", "id": sub["id"], "attributes": {"submitted": True}}})

    def verify(self, version, number):
        """(sent, words): what the store says about this version and build."""
        rows = self.versions(version)
        if not rows:
            return False, "the store has no version %s: it was never created, so never sent" % version
        row = next((r for r in rows if self.state(r) in SENT), rows[0])
        state = self.state(row)
        if state not in SENT:
            return False, "version %s is %s at the store: not in the review queue" % (version, state)
        status, build = self.http.get("/v1/appStoreVersions/%s/build" % row["id"], tolerant=True)
        attached = (((build or {}).get("data") or {}).get("attributes") or {}).get("version") if status < 300 else None
        # Without this a version that shipped last month would pass for today's build.
        if str(attached) != str(number):
            return False, "version %s is %s, but the build attached to it is %s, not %s" % (version, state, attached or "none", number)
        locs = (self.http.get("/v1/appStoreVersions/%s/appStoreVersionLocalizations" % row["id"])[1] or {}).get("data") or []
        if not any((x.get("attributes") or {}).get("whatsNew") for x in locs):
            say("note: the store holds no \"what is new\" text for version %s" % version)
        return True, "the store says %s" % state


# --- Google Play ------------------------------------------------------------

class Play:
    def __init__(self, android, dry=False):
        self.package, self.locale, self.track = android["package"], android["locale"], android["track"]
        self._token = None
        self.account = None
        self.http = Http("Google Play", endpoint("GOOGLE", GOOGLE), self.token, dry, self.hint)
        self.dry = dry

    def hint(self, status, _data):
        if status in (401, 403):
            # The account's address is not a secret: it is what the user grants the right to.
            return ("The service account %s lacks a right in Google Play's console. The user gives it the right to release "
                    "this app (Users and permissions), then this stage runs again" % (self.account or "(unknown)"))
        return ""

    def token(self):
        if self._token is None:
            try:
                with open(key_place("GO_LIVE_PLAY_KEY_PATH")) as fh:
                    account = json.load(fh)
                email, key = account["client_email"], account["private_key"]
                self.account = email
            except (ValueError, KeyError):
                raise Refusal("GO_LIVE_PLAY_KEY_PATH does not name a service account key")
            target = endpoint("GOOGLE_TOKEN", GOOGLE_TOKEN)
            now = int(time.time())
            # The audience is the real address even under test: it is part of what is signed.
            claim = web_token({"alg": "RS256", "typ": "JWT"}, {
                "iss": email, "scope": "https://www.googleapis.com/auth/androidpublisher", "aud": GOOGLE_TOKEN,
                "iat": now, "exp": now + 1800}, False, key_text=key)
            body = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": claim}).encode()
            try:
                with urllib.request.urlopen(urllib.request.Request(target, data=body, method="POST"), timeout=60) as resp:
                    self._token = json.loads(resp.read().decode())["access_token"]
            except urllib.error.HTTPError as err:
                raise Failure("Google would not accept the service account key (%d)" % err.code)
            except (urllib.error.URLError, OSError, ValueError, KeyError) as err:
                raise Failure("could not sign in to Google (%s)" % type(err).__name__)
        return self._token

    def app(self, rest):
        return "/applications/%s%s" % (self.package, rest)

    def release_of(self, code):
        """What the store says about the release that carries this build, read
        without opening an edit: (state, name) or (None, None)."""
        status, data = self.http.get(self.app("/tracks/%s/releases" % self.track), tolerant=True)
        if status >= 300:
            return None, None
        for rel in (data or {}).get("releases") or []:
            if any(str(a.get("versionCode")) == str(code) for a in rel.get("activeArtifacts") or []):
                return rel.get("releaseLifecycleState"), rel.get("releaseName")
        return None, None

    def send(self, version, code, notes):
        """Put an uploaded build on the track with its notes, and commit: that
        is what sends it for review."""
        state, _ = self.release_of(code)
        if state in PLAY_SENT:
            say("build %s is already on %s: %s" % (code, self.track, PLAY_SENT[state]))
            return
        h = self.http
        _, edit = h.write("open an edit at the store", "POST", self.app("/edits"), {})
        if edit is None:
            say("would: check that build %s was uploaded, put it on %s with its notes, and commit the edit" % (code, self.track))
            say("would: stop, and cancel nothing, if the store already has changes in review")
            return
        eid = edit["id"]
        try:
            bundles = (h.get(self.app("/edits/%s/bundles" % eid))[1] or {}).get("bundles") or []
            if str(code) not in [str(b.get("versionCode")) for b in bundles]:
                raise Failure("build %s is not among the builds the store holds (%s): the upload did not happen"
                              % (code, ", ".join(str(b.get("versionCode")) for b in bundles) or "none"))
            h.write("put build %s on %s" % (code, self.track), "PUT", self.app("/edits/%s/tracks/%s" % (eid, self.track)), {
                "track": self.track, "releases": [{
                    "name": "%s (%s)" % (version, code), "versionCodes": [str(code)], "status": "completed",
                    "releaseNotes": [{"language": self.locale, "text": notes}] if notes else []}]})
            # Left to itself the store cancels a review that is under way and
            # sends everything again. That is the user's call, not this tool's.
            status, data = h.write("commit the edit, which sends it for review", "POST",
                                   self.app("/edits/%s:commit?changesInReviewBehavior=ERROR_IF_IN_REVIEW" % eid), tolerant=True)
            if status >= 300:
                if "CHANGES_ALREADY_IN_REVIEW" in json.dumps(data):
                    raise Failure("the store already has changes in review, and this run cancelled nothing. Wait for that "
                                  "review, or cancel it in the store's console, then run this stage again")
                raise Failure("the store would not commit the edit (%d): %s" % (status, problem(data)))
            eid = None
        finally:
            if eid:
                self.drop(eid)

    def drop(self, eid):
        try:
            self.http.call("DELETE", self.app("/edits/" + eid))
        except Failure:
            pass   # an edit left open expires by itself

    def verify(self, code):
        state, name = self.release_of(code)
        if state in PLAY_SENT:
            return True, "the store says %s (%s)" % (PLAY_SENT[state], name)
        if state in PLAY_NOT_SENT:
            return False, "build %s is on %s, but %s" % (code, self.track, PLAY_NOT_SENT[state])
        # The store did not name a release for this build. Look the other way:
        # through an edit that is never committed and is dropped afterwards.
        status, edit = self.http.call("POST", self.app("/edits"), {})
        if not isinstance(edit, dict) or "id" not in edit:
            raise Failure("Google Play would not open an edit to look through (%d): %s" % (status, self.http.refused(status, edit)))
        try:
            bundles = (self.http.get(self.app("/edits/%s/bundles" % edit["id"]))[1] or {}).get("bundles") or []
            if str(code) not in [str(b.get("versionCode")) for b in bundles]:
                return False, "build %s was never uploaded to the store" % code
            tracks = (self.http.get(self.app("/edits/%s/tracks" % edit["id"]))[1] or {}).get("tracks") or []
            mine = next((t for t in tracks if t.get("track") == self.track), {})
            rel = next((r for r in mine.get("releases") or [] if str(code) in [str(c) for c in r.get("versionCodes") or []]), None)
            if rel is None:
                return False, "build %s was uploaded but is not on %s: it was never sent for review" % (code, self.track)
            if rel.get("status") not in ("completed", "inProgress"):
                return False, "build %s is on %s as %s: it is not in review" % (code, self.track, rel.get("status"))
            return True, "the store says it is on %s (%s); whether it is still in review was not read" % (self.track, rel.get("status"))
        finally:
            self.drop(edit["id"])


def notes_fit(platform, notes, review_notes=""):
    """A limit is a limit: refuse before anything is built."""
    if platform == "ios":
        if len(notes) > WHATS_NEW_CHARACTERS:
            raise Refusal("the notes are %d characters; the App Store takes %d" % (len(notes), WHATS_NEW_CHARACTERS))
        if len(review_notes.encode()) > REVIEW_NOTES_BYTES:
            raise Refusal("the notes for the reviewer are %d bytes; the App Store takes %d" % (len(review_notes.encode()), REVIEW_NOTES_BYTES))
    elif len(notes) > PLAY_NOTES_CHARACTERS:
        raise Refusal("the notes are %d characters; Google Play takes %d" % (len(notes), PLAY_NOTES_CHARACTERS))


def verify(mob, platform, version, number, dry=False):
    """One platform's answer as (exit status, last line)."""
    label = "%s %s (%s)" % (platform, version or "", number)
    try:
        if platform == "ios":
            sent, words = AppStore(m.platform_config(mob, "ios"), dry).verify(version, number)
        else:
            sent, words = Play(m.platform_config(mob, "android"), dry).verify(number)
    except (Failure, Refusal) as why:
        return g.FAILED, "COULD NOT ASK %s: %s" % (platform, why)
    return (g.OK, "SENT %s: %s" % (label, words)) if sent else (g.REFUSED, "NOT SENT %s: %s" % (label, words))


def cmd_verify(args):
    repo = g.find_repo()
    cfg = g.load_config(repo)
    mob = m.mobile_config(cfg)
    g.load_access(cfg)
    asked = []
    if args.ios:
        if not (args.version and args.build):
            raise Refusal("--ios needs --version and --build: without the build number, last month's release would pass")
        asked.append(("ios", args.version, args.build))
    if args.android:
        if not args.version_code:
            raise Refusal("--android needs --version-code")
        asked.append(("android", args.version, args.version_code))
    if not asked:
        raise Refusal("say which store to ask: --ios, --android or both")
    results = [verify(mob, *one) for one in asked]
    for _, line in results:
        g.answer(line)
    codes = [code for code, _ in results]
    return g.FAILED if g.FAILED in codes else g.REFUSED if g.REFUSED in codes else g.OK


def cmd_next_version(args):
    repo = g.find_repo()
    cfg = g.load_config(repo)
    mob = m.mobile_config(cfg)
    g.load_access(cfg)
    g.answer(AppStore(m.platform_config(mob, "ios")).next_version(args.version))
    return g.OK


def parser():
    ap = argparse.ArgumentParser(prog="stores.py", description="Ask the app stores what they hold.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--ios", action="store_true")
    v.add_argument("--android", action="store_true")
    v.add_argument("--version")
    v.add_argument("--build")
    v.add_argument("--version-code")
    v.set_defaults(fn=cmd_verify)
    n = sub.add_parser("next-version")
    n.add_argument("--version", required=True)
    n.set_defaults(fn=cmd_next_version)
    return ap


if __name__ == "__main__":
    args = parser().parse_args()
    try:
        sys.exit(args.fn(args))
    except Refusal as why:
        say("cannot do this: %s" % why)
        sys.exit(g.USAGE if args.cmd == "verify" else g.REFUSED)
    except Failure as why:
        say("could not ask: %s" % why)
        sys.exit(g.FAILED)
