"""The mobile release's tools, against stand-ins.

Nothing here reaches Expo, a store, a phone or a simulator. `eas`, `adb`,
`bundletool` and `xcrun` are small programs in a folder that is first on PATH,
and both stores, Google's sign-in and Expo's update service are one HTTP
server on this machine's loopback address. Everything they know is one file,
world.json, which the tests read back. The stand-in stores check the
signature on every request with keys made for the test, so a token that a
real store would refuse is refused here too.

  python3 -m unittest discover -s packs/go-live/mobile -p 'test_*.py'
"""

import base64
import http.server
import io
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "mobile-release")
PRODUCTION = "https://api.demo.example"

FAKE_EAS = r'''#!/usr/bin/env python3
import io, json, os, plistlib, subprocess, sys, tarfile, zipfile
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "eas.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
W = os.path.join(d, "world.json")
world = json.load(open(W))
def save(): json.dump(world, open(W, "w"))
def flag(*names):
    for n in names:
        if n in args: return args[args.index(n) + 1]
def app(): return json.load(open("app.json"))["expo"]
def plist(extra): return plistlib.dumps(dict({"CFBundleIdentifier": "example.demo.app", "CFBundleExecutable": "Demo",
    "CFBundleShortVersionString": app()["version"], "CFBundleVersion": "45"}, **extra), fmt=plistlib.FMT_BINARY)
cmd = args[0]
if cmd == "whoami": sys.exit(0 if world["signed_in"] else 1)
if cmd == "build:list":
    rows = [b for b in world["builds"] if b["platform"].lower() == flag("--platform") and b["buildProfile"] == flag("--build-profile", "-e")
            and (not flag("--git-commit-hash") or b["gitCommitHash"] == flag("--git-commit-hash"))
            and (not flag("--app-version") or b["appVersion"] == flag("--app-version"))
            and (not flag("--status") or b["status"].lower() == flag("--status"))]
    print(json.dumps(rows)); sys.exit(0)
if cmd == "build:view":
    b = next(x for x in world["builds"] if x["id"] == args[1])
    if b["polls"] > 0: b["polls"] -= 1
    else: b["status"] = os.environ.get("STUB_BUILD_ENDS") or "FINISHED"
    save(); print(json.dumps(b)); sys.exit(0)
if cmd == "build":
    profile, platform = flag("-e"), flag("-p")
    if "--local" in args:
        out = flag("--output")
        if profile == "store":
            with zipfile.ZipFile(out, "w") as z:
                z.writestr("Payload/Demo.app/Info.plist", plist({"DTSDKName": "iphoneos27.0"}))
        else:
            data = plist({"DTSDKName": "iphonesimulator27.0"})
            with tarfile.open(out, "w:gz") as t:
                info = tarfile.TarInfo("Demo.app/Info.plist"); info.size = len(data); t.addfile(info, io.BytesIO(data))
        world["local_builds"] = world.get("local_builds", 0) + 1; save()
        sys.exit(1 if os.environ.get("STUB_LOCAL_TIDY_FAILS") else 0)
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    b = {"id": "b-%d" % (len(world["builds"]) + 1), "platform": platform.upper(), "buildProfile": profile, "status": "IN_PROGRESS", "polls": 1,
         "gitCommitHash": head, "appVersion": os.environ.get("STUB_BUILT_VERSION") or app()["version"],
         "appBuildVersion": "140" if platform == "android" else "45",
         "artifacts": {"applicationArchiveUrl": "%s/artifact/%s-%s" % (os.environ["STUB_SERVER"], platform, profile)}}
    world["builds"].append(b); save()
    if os.environ.get("STUB_BUILD_WRITES"): open(os.environ["STUB_BUILD_WRITES"], "w").write("stamped by the build\n")
    if not os.environ.get("STUB_BUILD_SAYS_NOTHING"): print(json.dumps([b]))
    sys.exit(0)
if cmd == "submit":
    if os.environ.get("STUB_SUBMIT_FAILS"): sys.exit(1)
    if flag("-p") == "ios": world["apple"]["builds"]["45"] = {"id": "build-45", "state": "VALID"}
    else: world["play"]["uploaded"].append(140)
    save(); sys.exit(0)
if cmd == "channel:list":
    if world["channels"] is None: print("not json"); sys.exit(0)
    print(json.dumps({"currentPage": [{"name": k, "updateBranches": [{"name": b} for b in v]} for k, v in world["channels"].items()]})); sys.exit(0)
if cmd == "env:list":
    print("Environment: production"); [print("%s=value-not-to-be-seen" % n) for n in world["variables"]]; sys.exit(0)
if cmd == "env:exec":
    os.makedirs("dist", exist_ok=True)
    json.dump({"packed_from": open("../VERSION.txt").read().strip(), "settings": args[1], "command": args[2]}, open("dist/metadata.json", "w"))
    world["packs"] += 1; save(); sys.exit(0)
if cmd in ("update", "update:republish"):
    n = len(world["updates"]) + 1
    if os.environ.get("STUB_PUBLISH_FAILS_AT") == str(n): sys.exit(1)
    if cmd == "update":
        assert "--skip-bundler" in args and flag("--input-dir") == "dist", args
        row = {"branch": flag("--branch"), "runtimeVersion": os.environ.get("STUB_PUBLISHED_FOR") or app()["version"], "platform": flag("-p"),
               "pack": json.load(open("dist/metadata.json"))["packed_from"], "settings": flag("--environment")}
    else:
        old = next(u for u in world["updates"] if u["group"] == flag("--group") and u["platform"] == flag("-p"))
        row = dict(old, branch=flag("--destination-branch"))
    row.update(id="u-%d" % n, group="g-%d" % n, message=flag("--message"))
    world["updates"].append(row); save()
    print(json.dumps([row])); sys.exit(0)
sys.exit(252)
'''

FAKE_ADB = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "adb.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
W = os.path.join(d, "world.json"); world = json.load(open(W))
def save(): json.dump(world, open(W, "w"))
phone = world["phone"]
if args == ["devices"]:
    print("List of devices attached"); [print("%s\tdevice" % s) for s in phone["attached"]]; sys.exit(0)
rest = args[2:] if args[:1] == ["-s"] else args
if rest[:1] == ["uninstall"]: phone["installed"] = None; save(); sys.exit(0)
if rest[:1] == ["install"]: phone["installed"] = open(rest[-1]).read(); save(); sys.exit(0)
if rest[:4] == ["shell", "pm", "list", "packages"]:
    print("package:example.demo.app" if phone["installed"] else "package:other"); sys.exit(0)
if rest[:3] == ["shell", "dumpsys", "package"]: print("    versionCode=%s minSdk=24" % phone["code"] if phone["installed"] else ""); sys.exit(0)
if rest[:2] == ["logcat", "-c"]: sys.exit(0)
if rest[:3] == ["shell", "am", "start"]:
    print("Error: Activity class does not exist." if os.environ.get("STUB_NO_SCREEN") else "Starting: Intent"); sys.exit(0)
if rest[:2] == ["shell", "pidof"]: print("" if os.environ.get("STUB_APP_CRASHES") else "4242"); sys.exit(0)
if rest[:2] == ["logcat", "-d"]:
    if os.environ.get("STUB_APP_CRASHES"): print("E AndroidRuntime: FATAL EXCEPTION: main")
    else:
        print('I ReactNativeJS: Running "main"')
        if not os.environ.get("STUB_APP_HANGS"): print("I ReactNativeJS: app.first_screen_shown")
    sys.exit(0)
if rest[:2] == ["emu", "kill"]: sys.exit(0)
sys.exit(252)
'''

FAKE_BUNDLETOOL = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "bundletool.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
W = os.path.join(d, "world.json"); world = json.load(open(W))
opt = dict(a[2:].split("=", 1) for a in args[1:] if "=" in a)
if args[0] == "build-apks":
    if os.environ.get("STUB_NO_DEBUG_KEY"): print("WARNING: The APKs won't be signed and thus not installable"); sys.exit(0)
    open(opt["output"], "w").write(open(opt["bundle"]).read()); sys.exit(0)
if args[0] == "install-apks":
    world["phone"]["installed"] = open(opt["apks"]).read(); json.dump(world, open(W, "w")); sys.exit(0)
sys.exit(252)
'''

FAKE_XCRUN = r'''#!/usr/bin/env python3
import json, os, sys, time
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "xcrun.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
assert args[0] == "simctl", args
sub = args[1]
if sub == "list":
    print(json.dumps({"devices": {"com.apple.CoreSimulator.SimRuntime.iOS-27-0": [
        {"name": "iPhone 18", "deviceTypeIdentifier": "com.apple.CoreSimulator.SimDeviceType.iPhone-18"}]
        + ([{"name": "zuuba-launch-check-999999", "udid": "STALE-SIM", "state": "Shutdown", "deviceTypeIdentifier": "x"}]
           if os.environ.get("STUB_STALE_SIM") else [])}})); sys.exit(0)
if sub == "create": print("ABCDEF01-2345-6789-ABCD-EF0123456789"); sys.exit(0)
if sub == "spawn":
    if not os.environ.get("STUB_APP_HANGS"): print("Demo: app.first_screen_shown", flush=True)
    if os.environ.get("STUB_APP_CRASHES"): print("Demo: *** Terminating app due to uncaught exception", flush=True)
    time.sleep(30); sys.exit(0)
if sub == "launch":
    if os.environ.get("STUB_CRASH_REPORT"):
        folder = os.path.join(os.environ["HOME"], "Library", "Logs", "DiagnosticReports"); os.makedirs(folder, exist_ok=True)
        open(os.path.join(folder, "Demo-2026-12-02-101010.ips"), "w").write("crash")
    print("%s: %s" % (args[3], os.environ["STUB_APP_PID"])); sys.exit(0)
if sub in ("bootstatus", "install", "shutdown", "delete"): sys.exit(0)
sys.exit(252)
'''


def b64url_decode(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class Stores(http.server.BaseHTTPRequestHandler):
    """Both stores, Google's sign-in, Expo's files and Expo's update service."""

    def log_message(self, *_):
        pass

    def reply(self, status, body=None, kind="application/json", raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def signed(self, token, raw):
        """Whether a web token carries a signature its key really made."""
        try:
            head, claims, sig = token.split(".")
            sig = b64url_decode(sig)
            if raw:   # R then S, 32 bytes each: put back into the form openssl checks
                parts = []
                for half in (sig[:32], sig[32:]):
                    half = half.lstrip(b"\x00") or b"\x00"
                    parts.append(b"\x02" + bytes([len(half) + (half[0] >> 7)]) + (b"\x00" if half[0] >> 7 else b"") + half)
                assert len(sig) == 64
                sig = b"\x30" + bytes([len(parts[0] + parts[1])]) + parts[0] + parts[1]
            sig_file = os.path.join(self.server.dir, "sig-%d" % threading.get_ident())
            with open(sig_file, "wb") as fh:
                fh.write(sig)
            ok = subprocess.run(["/usr/bin/openssl", "dgst", "-sha256", "-verify", self.server.keys["ec.pub" if raw else "rsa.pub"],
                                 "-signature", sig_file], input=("%s.%s" % (head, claims)).encode(), capture_output=True).returncode == 0
            return json.loads(b64url_decode(claims)) if ok else None
        except Exception:
            return None

    def handle_one(self, method):
        world_path = os.path.join(self.server.dir, "world.json")
        with open(world_path) as fh:
            world = json.load(fh)
        url = urllib.parse.urlparse(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        length = int(self.headers.get("Content-Length") or 0)
        raw_body = self.rfile.read(length) if length else b""
        path = url.path
        answer = self.route(world, method, path, query, raw_body)
        world["calls"].append("%s %s" % (method, path + ("?" + url.query if "commit" in path else "")))
        with open(world_path, "w") as fh:
            json.dump(world, fh)
        self.reply(*answer[:2], **(answer[2] if len(answer) > 2 else {}))

    do_GET = lambda self: self.handle_one("GET")        # noqa: E731
    do_POST = lambda self: self.handle_one("POST")      # noqa: E731
    do_PATCH = lambda self: self.handle_one("PATCH")    # noqa: E731
    do_PUT = lambda self: self.handle_one("PUT")        # noqa: E731
    do_DELETE = lambda self: self.handle_one("DELETE")  # noqa: E731

    def route(self, world, method, path, query, raw_body):
        bearer = (self.headers.get("Authorization") or "")[len("Bearer "):]
        body = None
        if path == "/token":
            form = dict(urllib.parse.parse_qsl(raw_body.decode()))
            claims = self.signed(form.get("assertion", ""), raw=False)
            if not claims or claims.get("aud") != "https://oauth2.googleapis.com/token" or "androidpublisher" not in claims.get("scope", ""):
                return 401, {"error": "invalid_grant"}
            return 200, {"access_token": "token-not-to-be-seen"}
        if raw_body:
            body = json.loads(raw_body.decode())
        if path.startswith("/artifact/"):
            if path.endswith("android-store"):
                return 200, None, {"raw": b"the android store build", "kind": "application/octet-stream"}
            data, buf = plistlib.dumps({"CFBundleIdentifier": "example.demo.app", "CFBundleExecutable": "Demo",
                                        "DTSDKName": "iphonesimulator27.0"}), io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as t:
                info = tarfile.TarInfo("Demo.app/Info.plist")
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))
            return 200, None, {"raw": buf.getvalue(), "kind": "application/gzip"}
        if path == "/updates":
            branches = world["channels"].get(self.headers.get("expo-channel-name"), []) if world["channels"] else []
            rows = [u for u in world["updates"] if u["branch"] in branches and u["platform"] == self.headers.get("expo-platform")
                    and u["runtimeVersion"] == self.headers.get("expo-runtime-version")]
            if not rows:
                return 204, None
            manifest = {"id": rows[-1]["id"], "runtimeVersion": rows[-1]["runtimeVersion"], "launchAsset": {"key": "k"},
                        "extra": {"expoClient": {"extra": {"apiUrl": world["packed_with"]}}}}
            parts = [("manifest", json.dumps(manifest))] + ([("directive", json.dumps({"type": "rollBackToEmbedded"}))] if world["go_back"] else [])
            text = "".join('--edge\r\nContent-Disposition: form-data; name="%s"\r\nContent-Type: application/json\r\n\r\n%s\r\n' % p for p in parts)
            return 200, None, {"raw": (text + "--edge--\r\n").encode(), "kind": "multipart/mixed; boundary=edge"}
        if path.startswith("/apple/"):
            claims = self.signed(bearer, raw=True)
            if not claims or claims.get("aud") != "appstoreconnect-v1" or claims["exp"] - claims["iat"] > 1200 or world["apple"]["locked"]:
                return 401, {"errors": [{"code": "NOT_AUTHORIZED", "detail": "bad token"}]}
            if world["apple"].get("agreement"):
                return 403, {"errors": [{"code": "FORBIDDEN.REQUIRED_AGREEMENTS_MISSING_OR_EXPIRED", "detail": "agreement"}]}
            return self.apple(world["apple"], method, path[len("/apple"):], query, body)
        if path.startswith("/google/"):
            if bearer != "token-not-to-be-seen":
                return 401, {"error": {"status": "UNAUTHENTICATED", "message": "no"}}
            if world["play"].get("forbidden"):
                return 403, {"error": {"status": "PERMISSION_DENIED", "message": "The caller does not have permission"}}
            return self.google(world["play"], method, path[len("/google"):], query, body)
        return 404, {"error": "unmocked"}

    def apple(self, a, method, path, query, body):
        versions = a["versions"]
        by_id = {v["id"]: v for v in versions.values()}
        row = lambda v: {"id": v["id"], "attributes": {"versionString": v["string"], "appVersionState": v["state"]}}   # noqa: E731
        seg = path.strip("/").split("/")
        if method == "GET" and path == "/v1/builds":
            b = a["builds"].get(query.get("filter[version]"))
            return 200, {"data": [{"id": b["id"], "attributes": {"version": query["filter[version]"], "processingState": b["state"]}}] if b else []}
        if method == "GET" and path.endswith("/appStoreVersions"):
            v = versions.get(query.get("filter[versionString]"))
            return 200, {"data": [row(v)] if v else []}
        if method == "POST" and path == "/v1/appStoreVersions":
            string = body["data"]["attributes"]["versionString"]
            versions[string] = {"id": "ver-" + string, "string": string, "state": "PREPARE_FOR_SUBMISSION", "build": None, "whatsNew": "", "notes": None}
            return 201, {"data": row(versions[string])}
        if seg[:2] == ["v1", "appStoreVersions"] and len(seg) > 3:
            v = by_id[seg[2]]
            if seg[3:] == ["relationships", "build"]:
                if method == "GET":
                    return 200, {"data": {"type": "builds", "id": v["build"]} if v["build"] else None}
                v["build"] = body["data"]["id"]
                return 204, None
            if seg[3:] == ["build"]:
                number = next((n for n, b in a["builds"].items() if b["id"] == v["build"]), None)
                return 200, {"data": {"id": v["build"], "attributes": {"version": number}} if number else None}
            if seg[3:] == ["appStoreVersionLocalizations"]:
                return 200, {"data": [{"id": "loc-" + v["id"], "attributes": {"locale": "en-US", "whatsNew": v["whatsNew"]}}]}
            if seg[3:] == ["appStoreReviewDetail"]:
                return (200, {"data": {"id": "detail-" + v["id"], "attributes": {"notes": v["notes"]}}}) if v["notes"] is not None else (404, {"errors": [{"code": "NOT_FOUND"}]})
        if method == "PATCH" and seg[:2] == ["v1", "appStoreVersionLocalizations"]:
            by_id[seg[2][len("loc-"):]]["whatsNew"] = body["data"]["attributes"]["whatsNew"]
            return 200, {"data": {}}
        if method == "POST" and path == "/v1/appStoreReviewDetails":
            by_id[body["data"]["relationships"]["appStoreVersion"]["data"]["id"]]["notes"] = body["data"]["attributes"]["notes"]
            return 201, {"data": {}}
        if method == "PATCH" and seg[:2] == ["v1", "appStoreReviewDetails"]:
            by_id[seg[2][len("detail-"):]]["notes"] = body["data"]["attributes"]["notes"]
            return 200, {"data": {}}
        if path == "/v1/reviewSubmissions":
            if method == "GET":
                return 200, {"data": [a["submission"]] if a["submission"] and a["submission"]["attributes"]["state"] == query.get("filter[state]") else []}
            a["submission"] = {"id": "sub-%d" % (a["made"] + 1), "attributes": {"state": "READY_FOR_REVIEW"}, "items": []}
            a["made"] += 1
            return 201, {"data": a["submission"]}
        if method == "POST" and path == "/v1/reviewSubmissionItems":
            vid = body["data"]["relationships"]["appStoreVersion"]["data"]["id"]
            if vid in a["submission"]["items"]:
                return 409, {"errors": [{"code": "ENTITY_ERROR", "detail": "already associated with this submission"}]}
            a["submission"]["items"].append(vid)
            by_id[vid]["state"] = "READY_FOR_REVIEW"
            return 201, {"data": {}}
        if method == "PATCH" and seg[:2] == ["v1", "reviewSubmissions"]:
            if a["busy"] > 0:
                a["busy"] -= 1
                return 500, {"errors": [{"code": "UNEXPECTED_ERROR", "detail": "try later"}]}
            a["submission"]["attributes"]["state"] = "WAITING_FOR_REVIEW"
            for vid in a["submission"]["items"]:
                by_id[vid]["state"] = "WAITING_FOR_REVIEW"
            return 200, {"data": a["submission"]}
        return 500, {"errors": [{"code": "UNMOCKED", "detail": "%s %s" % (method, path)}]}

    def google(self, p, method, path, query, body):
        base = "/applications/example.demo.app"
        assert path.startswith(base), path
        rest = path[len(base):]
        if rest == "/tracks/production/releases":
            return (200, {"releases": p["releases"]}) if p["releases"] is not None else (404, {"error": {"status": "NOT_FOUND", "message": "no"}})
        if method == "POST" and rest == "/edits":
            p["edits"] += 1
            p["open"] = "edit-%d" % p["edits"]
            return 200, {"id": p["open"]}
        if method == "DELETE" and rest.startswith("/edits/"):
            p["open"] = None
            return 204, None
        if rest.endswith("/bundles"):
            return 200, {"bundles": [{"versionCode": c} for c in p["uploaded"]]}
        if method == "PUT" and rest.endswith("/tracks/production"):
            p["pending"] = body
            return 200, body
        if method == "GET" and rest.endswith("/tracks"):
            return 200, {"tracks": [{"track": "production", "releases": p["track"]}]}
        if method == "POST" and rest.endswith(":commit"):
            p["commit_query"] = query
            if p["in_review"] and query.get("changesInReviewBehavior") == "ERROR_IF_IN_REVIEW":
                return 400, {"error": {"status": "FAILED_PRECONDITION", "message": "You already have changes in review.",
                                       "details": [{"reason": "CHANGES_ALREADY_IN_REVIEW"}]}}
            rel = p["pending"]["releases"][0]
            p["track"] = [rel]
            p["releases"] = [{"releaseName": rel["name"], "track": "production", "releaseLifecycleState": p["becomes"],
                              "activeArtifacts": [{"versionCode": int(c)} for c in rel["versionCodes"]]}]
            p["open"] = None
            return 200, {"id": "committed"}
        return 500, {"error": {"status": "UNMOCKED", "message": "%s %s" % (method, rest)}}


CONFIG = {"go_live_version": 1, "project": "demo", "mobile": {
    "app_dir": "mobile", "profiles": {"store": "store", "simulator": "simulator", "submit": "store"},
    "ios": {"app_id": "9000000001", "bundle_id": "example.demo.app", "locale": "en-US"},
    "android": {"package": "example.demo.app", "locale": "en-US", "track": "production", "activity": ".MainActivity"},
    "launch_check": {"seconds": 25, "ready_line": "app.first_screen_shown"},
    "update": {"branch": "production", "staging_branch": "production-staged", "channel": "production", "environment": "production",
               "address": "", "export": "npx expo export --platform all --output-dir dist", "required_variables": ["EXPO_PUBLIC_API_ADDRESS"],
               "manifest_must_hold": [PRODUCTION]}}}

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
KEYS = {}


def setUpModule():
    """One pair of keys for the whole run: an EC key as the App Store issues,
    and a service account file as Google issues. Made here, used nowhere else."""
    d = tempfile.mkdtemp(prefix="go-live-keys-")
    KEYS["dir"] = d
    ssl = lambda *a: subprocess.run(["/usr/bin/openssl"] + list(a), check=True, capture_output=True)   # noqa: E731
    ssl("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", os.path.join(d, "ec.p8"))
    ssl("ec", "-in", os.path.join(d, "ec.p8"), "-pubout", "-out", os.path.join(d, "ec.pub"))
    ssl("genrsa", "-out", os.path.join(d, "rsa.pem"), "2048")
    ssl("rsa", "-in", os.path.join(d, "rsa.pem"), "-pubout", "-out", os.path.join(d, "rsa.pub"))
    with open(os.path.join(d, "rsa.pem")) as fh:
        KEYS["rsa_text"] = fh.read()
    with open(os.path.join(d, "play.json"), "w") as fh:
        json.dump({"client_email": "releaser@paperboat.example", "private_key": KEYS["rsa_text"]}, fh)
    ssl("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", os.path.join(d, "other.p8"))
    for name in ("ec.p8", "ec.pub", "rsa.pub", "play.json", "other.p8"):
        KEYS[name] = os.path.join(d, name)


def tearDownModule():
    shutil.rmtree(KEYS["dir"], ignore_errors=True)


def git(cwd, *args):
    p = subprocess.run(["git"] + list(args), cwd=cwd, env=dict(os.environ, **GIT_ENV), capture_output=True, text=True)
    assert p.returncode == 0, "git %s: %s" % (" ".join(args), p.stderr)
    return p.stdout.strip()


def write(root, path, text):
    full = os.path.join(root, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as fh:
        fh.write(text)


class World:
    """An app at version 1.4.0, with commit A released and commit B landed."""

    def __init__(self, case, policy="appVersion", **mobile):
        tmp = tempfile.TemporaryDirectory(prefix="go-live-test-")
        case.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.repo, self.bin = os.path.join(self.dir, "repo"), os.path.join(self.dir, "bin")
        os.makedirs(self.bin)
        for name, text in (("eas", FAKE_EAS), ("adb", FAKE_ADB), ("bundletool", FAKE_BUNDLETOOL), ("xcrun", FAKE_XCRUN)):
            with open(os.path.join(self.bin, name), "w") as fh:
                fh.write(text.replace("#!/usr/bin/env python3", "#!" + sys.executable, 1))
            os.chmod(os.path.join(self.bin, name), 0o755)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stores)
        self.server.dir, self.server.keys = self.dir, KEYS
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        case.addCleanup(self.server.server_close)
        case.addCleanup(self.server.shutdown)
        self.at = "http://127.0.0.1:%d" % self.server.server_address[1]
        config = json.loads(json.dumps(CONFIG))
        config["mobile"]["update"]["address"] = self.at + "/updates"
        for key, value in mobile.items():
            config["mobile"][key].update(value)
        os.makedirs(self.repo)
        git(self.repo, "init", "-q")
        git(self.repo, "symbolic-ref", "HEAD", "refs/heads/main")
        write(self.repo, ".zuuba/go-live.json", json.dumps(config, indent=2))
        write(self.repo, ".gitignore", "mobile/dist/\n")
        write(self.repo, "mobile/app.json", json.dumps({"expo": {"version": "1.4.0", "runtimeVersion": {"policy": policy}}}, indent=2))
        self.A = self.commit("A")
        self.B = self.commit("B", ("mobile/screen.txt", "new screen\n"))
        self.world = {"signed_in": True, "builds": [], "updates": [], "packs": 0, "calls": [], "go_back": False, "packed_with": PRODUCTION,
                      "channels": {"production": ["production"]}, "variables": ["EXPO_PUBLIC_API_ADDRESS"],
                      "phone": {"attached": ["emulator-5554"], "installed": None, "code": "140"},
                      "apple": {"builds": {}, "versions": {}, "submission": None, "made": 0, "busy": 0, "locked": False},
                      "play": {"uploaded": [], "releases": [], "track": [], "edits": 0, "open": None, "pending": None, "in_review": False,
                               "becomes": "RELEASE_LIFECYCLE_STATE_IN_REVIEW", "commit_query": None}}
        self.save()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("EXPO_", "EAS_", "STUB_", "ZUUBA_", "GO_LIVE_", "ANDROID_"))}
        self.env.update(GIT_ENV, PATH="%s:/usr/bin:/bin" % self.bin, STUB_DIR=self.dir, STUB_SERVER=self.at, STUB_APP_PID=str(os.getpid()),
                        HOME=os.path.join(self.dir, "home"), ZUUBA_GOLIVE_STATE=os.path.join(self.dir, "state"),
                        ZUUBA_GOLIVE_POLL_SECONDS="0.01", ZUUBA_GOLIVE_TEST_HOLD_SECONDS="0.2", ZUUBA_GOLIVE_TEST_RETRY_SECONDS="0.01,0.01",
                        ZUUBA_GOLIVE_TEST_APPLE=self.at + "/apple", ZUUBA_GOLIVE_TEST_GOOGLE=self.at + "/google",
                        ZUUBA_GOLIVE_TEST_GOOGLE_TOKEN=self.at + "/token", ZUUBA_GOLIVE_TEST_MINUTES="0.05",
                        EXPO_ASC_API_KEY_PATH=KEYS["ec.p8"], EXPO_ASC_KEY_ID="KEYID", EXPO_ASC_ISSUER_ID="issuer",
                        GO_LIVE_PLAY_KEY_PATH=KEYS["play.json"])
        write(self.dir, "notes.txt", "Faster start.\nFixes.\n")

    def commit(self, label, *files):
        for path, text in files:
            write(self.repo, path, text)
        write(self.repo, "VERSION.txt", label + "\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", label)
        return git(self.repo, "rev-parse", "HEAD")

    def save(self):
        with open(os.path.join(self.dir, "world.json"), "w") as fh:
            json.dump(self.world, fh)

    def load(self):
        with open(os.path.join(self.dir, "world.json")) as fh:
            self.world = json.load(fh)
        return self.world

    def tool(self, name, *args, **extra):
        env = dict(self.env, **{k: v for k, v in extra.items() if v is not None})
        for key, value in extra.items():
            if value is None:
                env.pop(key, None)
        p = subprocess.run([sys.executable, os.path.join(TOOLS, name)] + list(args), cwd=self.repo, env=env, capture_output=True, text=True)
        p.lines = p.stdout.strip().splitlines()
        p.last = (p.lines or [""])[-1]
        return p

    def log(self, name):
        try:
            with open(os.path.join(self.dir, name + ".log")) as fh:
                return [json.loads(line) for line in fh if line.strip()]
        except OSError:
            return []

    def eas(self, *first):
        return [c for c in self.log("eas") if tuple(c[:len(first)]) == first]

    def store_writes(self):
        return [c for c in self.load()["calls"] if not c.startswith("GET") and c != "POST /token"]

    def build(self, platform, *more, **extra):
        return self.tool("store_build.py", "run", "--platform", platform, "--commit", self.B, "--version", "1.4.0", "--tree", self.repo,
                         "--notes-file", os.path.join(self.dir, "notes.txt"), *(more or ("--server-runs", self.B)), **extra)


class AskingTheStores(unittest.TestCase):
    def sent(self, w, build="45"):
        w.world["apple"]["builds"]["45"] = {"id": "build-45", "state": "VALID"}
        w.world["apple"]["versions"]["1.4.0"] = {"id": "ver-1", "string": "1.4.0", "state": "WAITING_FOR_REVIEW", "build": "build-" + build,
                                                 "whatsNew": "x", "notes": None}
        w.world["apple"]["builds"].setdefault(build, {"id": "build-" + build, "state": "VALID"})
        w.world["play"]["releases"] = [{"releaseName": "1.4.0 (140)", "releaseLifecycleState": "RELEASE_LIFECYCLE_STATE_IN_REVIEW",
                                        "activeArtifacts": [{"versionCode": 140}]}]
        w.save()

    def ask(self, w, **extra):
        return w.tool("stores.py", "verify", "--ios", "--version", "1.4.0", "--build", "45", "--android", "--version-code", "140", **extra)

    def test_sent_is_said_only_when_the_store_says_so_and_asking_writes_nothing(self):
        w = World(self)
        self.sent(w)
        p = self.ask(w)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.lines, ["SENT ios 1.4.0 (45): the store says WAITING_FOR_REVIEW",
                                   "SENT android 1.4.0 (140): the store says in review (1.4.0 (140))"])
        self.assertEqual(w.store_writes(), [])

    def test_a_version_never_sent_or_carrying_another_build_is_not_sent(self):
        w = World(self)
        p = self.ask(w)
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("NOT SENT ios 1.4.0 (45): the store has no version 1.4.0", p.lines[0])
        self.assertIn("NOT SENT android 1.4.0 (140): build 140 was never uploaded", p.lines[1])
        self.assertIsNone(w.load()["play"]["open"])   # the edit it looked through was dropped, never committed
        self.assertIsNone(w.world["play"]["commit_query"])
        w = World(self)
        self.sent(w, build="44")   # last month's build is the one attached
        p = self.ask(w)
        self.assertEqual(p.returncode, 3)
        self.assertIn("the build attached to it is 44, not 45", p.lines[0])
        w = World(self)
        self.sent(w)
        w.world["apple"]["versions"]["1.4.0"]["state"] = "PREPARE_FOR_SUBMISSION"
        w.world["play"]["releases"][0]["releaseLifecycleState"] = "RELEASE_LIFECYCLE_STATE_NOT_SENT_FOR_REVIEW"
        w.save()
        p = self.ask(w)
        self.assertEqual(p.returncode, 3)
        self.assertIn("is PREPARE_FOR_SUBMISSION at the store: not in the review queue", p.lines[0])
        self.assertIn("it waits for someone to send it for review", p.lines[1])

    def test_a_refusal_says_what_the_user_can_do_about_it(self):
        w = World(self)
        w.world["play"]["forbidden"] = True
        w.world["apple"]["agreement"] = True
        w.save()
        p = self.ask(w)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("An agreement in App Store Connect waits for the account holder", p.stdout)
        self.assertIn("The service account releaser@paperboat.example lacks a right", p.stdout)
        self.assertNotIn(KEYS["rsa_text"].splitlines()[1], p.stdout + p.stderr)
        w = World(self)
        w.world["apple"]["locked"] = True
        w.save()
        p = w.tool("stores.py", "verify", "--ios", "--version", "1.4.0", "--build", "45")
        self.assertIn("The store refused the key KEYID", p.stdout)

    def test_could_not_ask_is_neither_a_yes_nor_a_no(self):
        w = World(self)
        self.sent(w)
        p = self.ask(w, EXPO_ASC_API_KEY_PATH=KEYS["other.p8"])   # a key the store does not know
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertTrue(p.lines[0].startswith("COULD NOT ASK ios:"), p.lines)
        self.assertTrue(p.lines[1].startswith("SENT android"), p.lines)
        p = self.ask(w, GO_LIVE_PLAY_KEY_PATH=None)
        self.assertEqual(p.returncode, 1)
        self.assertIn("COULD NOT ASK android: GO_LIVE_PLAY_KEY_PATH is not set", p.lines[1])
        self.assertEqual(w.tool("stores.py", "verify", "--ios", "--version", "1.4.0").returncode, 2)   # no build number: refuse to ask

    def test_no_key_and_no_token_is_ever_printed_or_passed_as_an_argument(self):
        w = World(self)
        self.sent(w)
        p = self.ask(w)
        seen = p.stdout + p.stderr
        for secret in ("token-not-to-be-seen", KEYS["rsa_text"].splitlines()[1], "PRIVATE KEY"):
            self.assertNotIn(secret, seen)

    def test_a_stand_in_address_must_be_on_this_machine(self):
        w = World(self)
        self.sent(w)
        p = self.ask(w, ZUUBA_GOLIVE_TEST_APPLE="http://elsewhere.example/apple")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("must be a stand-in on this machine", p.lines[0])

    def test_the_next_free_version_steps_over_a_sent_one_and_stays_on_an_unfinished_one(self):
        w = World(self)
        w.world["apple"]["versions"]["1.4.0"] = {"id": "v", "string": "1.4.0", "state": "WAITING_FOR_REVIEW", "build": None, "whatsNew": "", "notes": None}
        w.save()
        self.assertEqual(w.tool("stores.py", "next-version", "--version", "1.4.0").stdout.strip(), "1.4.1")
        w.world["apple"]["versions"]["1.4.0"]["state"] = "READY_FOR_REVIEW"
        w.save()
        self.assertEqual(w.tool("stores.py", "next-version", "--version", "1.4.0").stdout.strip(), "1.4.0")


class StoreBuild(unittest.TestCase):
    def test_a_dry_run_builds_nothing_sends_nothing_and_writes_nothing_down(self):
        for platform in ("android", "ios"):
            w = World(self)
            p = w.build(platform, "--server-runs", w.B, "--dry-run")
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertTrue(p.last.startswith("DRY RUN, nothing changed"), p.last)
            self.assertIn("would: ask Expo to make the store build", p.stderr)
            self.assertIn("would: upload the build to the store", p.stderr)
            self.assertEqual((w.eas("build"), w.eas("submit"), w.store_writes()), ([], [], []))
            self.assertEqual(w.log("adb") + w.log("xcrun"), [])
            self.assertFalse(os.path.exists(os.path.join(w.dir, "state", "mobile-%s.json" % platform)))

    def test_android_is_built_once_started_once_uploaded_sent_and_then_the_store_is_asked(self):
        w = World(self)
        p = w.build("android")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.last, "SENT android 1.4.0 (140): the store says in review (1.4.0 (140)); started once and stayed up")
        self.assertEqual(len(w.eas("build")), 1)
        self.assertIn("--no-wait", w.eas("build")[0])
        # The file started on the emulator is the file Expo built, and it is the build number being sent.
        self.assertEqual(w.load()["phone"]["installed"], None)          # removed again afterwards
        self.assertIn(["-s", "emulator-5554", "shell", "am", "start", "-n", "example.demo.app/.MainActivity"], w.log("adb"))
        self.assertEqual(w.eas("submit")[0][:7], ["submit", "-p", "android", "-e", "store", "--id", "b-1"])
        play = w.world["play"]
        self.assertEqual(play["pending"]["releases"][0]["releaseNotes"], [{"language": "en-US", "text": "Faster start.\nFixes."}])
        self.assertEqual(play["commit_query"], {"changesInReviewBehavior": "ERROR_IF_IN_REVIEW"})
        calls = w.world["calls"]   # the last thing done is asking the store, after the commit that sends it
        self.assertTrue(calls[-1].startswith("GET") and calls[-1].endswith("/tracks/production/releases"), calls[-1])
        self.assertLess(calls.index(next(c for c in calls if ":commit" in c)), len(calls) - 1)
        self.assertIn("state=exited", w.tool("store_build.py", "status", "--platform", "android").lines[0])
        self.assertIn("finished=build,launch,upload,review,verify", w.tool("store_build.py", "status", "--platform", "android").last)

    def test_a_file_the_build_left_in_the_tree_is_named_and_never_committed(self):
        w = World(self)
        p = w.build("android", "--server-runs", w.B, STUB_BUILD_WRITES="build-info.json")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("the run left files changed in the tree (mobile/build-info.json). Never commit them", p.stderr)
        self.assertEqual(git(w.repo, "rev-parse", "HEAD"), w.B)

    def test_ios_is_started_from_a_simulator_build_of_the_same_commit_then_sent(self):
        w = World(self)
        write(w.dir, "review.txt", "Sign in with the demo account.\n")
        p = w.build("ios", "--server-runs", w.B, "--review-notes-file", os.path.join(w.dir, "review.txt"))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.last, "SENT ios 1.4.0 (45): the store says WAITING_FOR_REVIEW; started once and stayed up "
                                 "(a simulator build of the same commit)")
        self.assertEqual([c[c.index("-e") + 1] for c in w.eas("build")], ["store", "simulator"])
        sims = [c[1] for c in w.log("xcrun")]
        self.assertEqual([s for s in sims if s in ("create", "install", "launch", "delete")], ["create", "install", "launch", "delete"])
        v = w.load()["apple"]["versions"]["1.4.0"]
        self.assertEqual((v["build"], v["whatsNew"], v["notes"]), ("build-45", "Faster start.\nFixes.", "Sign in with the demo account."))
        self.assertEqual(w.world["apple"]["made"], 1)

    def refused(self, w, p, words):
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertTrue(p.last.startswith("REFUSED, nothing changed:"), p.last)
        self.assertIn(words, p.last)
        self.assertEqual((w.eas("build"), w.eas("submit"), w.store_writes()), ([], [], []))

    def test_the_apps_never_go_out_before_the_server_side_has_landed(self):
        w = World(self)
        self.refused(w, w.build("android", "--server-runs", w.A), "release the server side first")
        self.refused(w, w.build("android", "--tree", w.repo), "say what production runs")
        self.assertEqual(w.build("android", "--no-server").returncode, 0)

    def test_it_refuses_what_it_can_see_is_wrong_before_building(self):
        w = World(self)
        write(w.repo, "mobile/screen.txt", "edited, not committed\n")
        self.refused(w, w.build("android"), "files that are not committed")
        w = World(self)
        write(w.dir, "notes.txt", "x" * 501)
        self.refused(w, w.build("android"), "501 characters; Google Play takes 500")
        w = World(self)
        w.world["apple"]["versions"]["1.4.0"] = {"id": "v", "string": "1.4.0", "state": "READY_FOR_DISTRIBUTION", "build": None, "whatsNew": "", "notes": None}
        w.world["signed_in"] = True
        w.save()
        self.refused(w, w.build("ios"), "version 1.4.0 is spent at the App Store; the next free one is 1.4.1")
        w = World(self)
        w.world["signed_in"] = False
        w.save()
        self.refused(w, w.build("android"), "not signed in to Expo")
        w = World(self)
        self.refused(w, w.build("android", GO_LIVE_PLAY_KEY_PATH=None), "GO_LIVE_PLAY_KEY_PATH is not set")

    def stopped(self, p, stage, words):
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertTrue(p.last.startswith("STOPPED at %s:" % stage), p.last)
        self.assertIn(words, p.last)

    def test_a_build_that_does_not_stay_up_is_never_uploaded(self):
        w = World(self)
        p = w.build("android", STUB_APP_CRASHES="1")
        self.stopped(p, "launch", "do NOT send it")
        self.assertEqual((w.eas("submit"), w.store_writes()), ([], []))
        w = World(self)
        self.stopped(w.build("ios", STUB_APP_HANGS="1"), "launch", "never logged 'app.first_screen_shown'")
        self.assertEqual(w.eas("submit"), [])

    def test_a_run_that_stopped_is_resumed_where_it_stopped_and_the_build_is_not_made_again(self):
        w = World(self)
        w.world["phone"]["attached"] = []          # no emulator: the look could not happen
        w.save()
        p = w.build("android")
        self.stopped(p, "launch", "says nothing about the build")
        self.assertIn("Finished before it: build", p.last)
        w.load()["phone"]["attached"] = ["emulator-5554"]
        w.save()
        again = w.build("android")                 # the same command, without saying resume
        self.assertEqual(again.returncode, 3, again.stdout)
        self.assertIn("Carry on with --resume", again.last)
        p = w.build("android", "--server-runs", w.B, "--resume")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(p.last.startswith("SENT android"), p.last)
        self.assertEqual(len(w.eas("build")), 1)
        self.assertIn("build: done in an earlier run", p.stderr)

    def test_a_build_expo_already_has_for_the_commit_is_used_not_made_again(self):
        w = World(self)   # a run died before it wrote anything down; Expo is still building
        w.world["builds"].append({"id": "b-9", "platform": "ANDROID", "buildProfile": "store", "status": "IN_PROGRESS", "polls": 2,
                                  "gitCommitHash": w.B, "appVersion": "1.4.0", "appBuildVersion": "140",
                                  "artifacts": {"applicationArchiveUrl": w.at + "/artifact/android-store"}})
        w.save()
        p = w.build("android")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(w.eas("build"), [])
        self.assertIn("--id", w.eas("submit")[0])
        self.assertEqual(w.eas("submit")[0][w.eas("submit")[0].index("--id") + 1], "b-9")

    def test_a_build_the_client_did_not_name_is_found_by_asking_expo(self):
        w = World(self)
        p = w.build("android", STUB_BUILD_SAYS_NOTHING="1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((len(w.eas("build")), w.eas("submit")[0][6]), (1, "b-1"))

    def test_an_upload_the_store_already_holds_is_not_sent_again(self):
        w = World(self)
        self.stopped(w.build("ios", STUB_SUBMIT_FAILS="1"), "upload", "upload the build to the store")
        w.load()["apple"]["builds"]["45"] = {"id": "build-45", "state": "VALID"}   # it had arrived after all
        w.save()
        p = w.build("ios", "--server-runs", w.B, "--resume")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len(w.eas("submit")), 1)

    def test_a_clean_run_is_still_not_sent_when_the_store_says_otherwise(self):
        w = World(self)
        w.world["play"]["becomes"] = "RELEASE_LIFECYCLE_STATE_NOT_SENT_FOR_REVIEW"   # held back in the store's console
        w.save()
        p = w.build("android")
        self.stopped(p, "verify", "NOT SENT android 1.4.0 (140)")
        self.assertNotIn("\nSENT", "\n" + p.stdout)

    def test_a_review_already_under_way_is_not_cancelled(self):
        w = World(self)
        w.world["play"]["in_review"] = True
        w.save()
        p = w.build("android")
        self.stopped(p, "review", "this run cancelled nothing")
        self.assertEqual(w.load()["play"]["track"], [])
        self.assertIsNone(w.world["play"]["open"])

    def test_the_store_being_busy_for_a_moment_does_not_leave_a_version_half_sent(self):
        w = World(self)
        w.world["apple"]["busy"] = 2
        w.save()
        self.assertEqual(w.build("ios").returncode, 0)
        w = World(self)
        w.world["apple"]["busy"] = 9
        w.save()
        self.stopped(w.build("ios"), "review", "send the submission for review")
        w.load()["apple"]["busy"] = 0
        w.save()
        p = w.build("ios", "--server-runs", w.B, "--resume")   # the version sits in the one open submission: finish it
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(w.load()["apple"]["made"], 1)

    def test_a_build_of_another_version_or_a_build_that_failed_stops_at_build(self):
        w = World(self)
        self.stopped(w.build("android", STUB_BUILT_VERSION="1.3.9"), "build", "the build is version 1.3.9")
        w = World(self)
        self.stopped(w.build("android", STUB_BUILD_ENDS="ERRORED"), "build", "ended errored")

    def test_an_ios_build_made_on_this_machine_is_identified_from_the_file_itself(self):
        w = World(self, ios={"build_on": "machine"})
        p = w.build("ios", STUB_LOCAL_TIDY_FAILS="1")   # the client exits 1 after writing the file
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("SENT ios 1.4.0 (45)", p.last)
        self.assertEqual(w.load().get("local_builds"), 2)   # the store build and the simulator build
        self.assertIn("--path", w.eas("submit")[0])

    def test_not_starting_the_build_is_possible_only_by_saying_so_and_is_said_back(self):
        w = World(self)
        p = w.build("android", "--server-runs", w.B, "--skip-launch-check")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(p.last.endswith("not started before sending, on the user's word"), p.last)
        self.assertEqual(w.log("adb"), [])

    def test_built_from_asks_expo_which_commit_a_version_was_built_from(self):
        w = World(self)
        self.assertEqual(w.build("android").returncode, 0)
        p = w.tool("store_build.py", "built-from", "--version", "1.4.0", "--platform", "android")
        self.assertEqual((p.returncode, p.last), (0, "android " + w.B), p.stderr)
        self.assertEqual(w.tool("store_build.py", "built-from", "--version", "1.2.0", "--platform", "android").returncode, 1)


class LaunchCheck(unittest.TestCase):
    def android(self, w, *more, **extra):
        write(w.dir, "app.aab", "the build")
        return w.tool("launch_check.py", "android", os.path.join(w.dir, "app.aab"), *more, **extra)

    def test_android_pass_fail_and_could_not_run_are_three_different_answers(self):
        w = World(self)
        p = self.android(w, "--expect-code", "140")
        self.assertEqual((p.returncode, p.last), (0, "LAUNCH_CHECK=pass"), p.stderr)
        for extra, words in (({"STUB_APP_CRASHES": "1"}, "it crashed as it opened"), ({"STUB_APP_HANGS": "1"}, "never logged"),
                             ({"STUB_NO_SCREEN": "1"}, "opening screen would not start")):
            p = self.android(World(self), **extra)
            self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
            self.assertIn("LAUNCH_CHECK=build-fails", p.last)
            self.assertIn(words, p.last)
        p = self.android(World(self), "--expect-code", "139")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("LAUNCH_CHECK=could-not-run: the build installed is number 140, not 139", p.last)
        p = self.android(World(self), STUB_NO_DEBUG_KEY="1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("no debug key", p.last)

    def test_android_never_touches_a_real_phone(self):
        w = World(self)
        w.world["phone"]["attached"] = ["R58M123ABC"]   # a phone on a cable, and no emulator
        w.world["phone"]["installed"] = "the owner's own copy"
        w.save()
        p = self.android(w)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("no emulator is running", p.last)
        self.assertEqual(w.load()["phone"]["installed"], "the owner's own copy")

    def test_a_dry_run_installs_nothing(self):
        w = World(self)
        p = self.android(w, "--dry-run")
        self.assertEqual((p.returncode, p.last), (0, "DRY RUN, nothing changed"), p.stderr)
        self.assertEqual(w.log("adb"), [["devices"]])

    def ios_app(self, w, sdk="iphonesimulator27.0"):
        app = os.path.join(w.dir, "Demo.app")
        os.makedirs(app, exist_ok=True)
        with open(os.path.join(app, "Info.plist"), "wb") as fh:
            plistlib.dump({"CFBundleIdentifier": "example.demo.app", "CFBundleExecutable": "Demo", "DTSDKName": sdk}, fh)
        return app

    def test_ios_reads_the_systems_crash_report_and_clears_simulators_left_by_dead_runs(self):
        w = World(self)
        p = w.tool("launch_check.py", "ios", self.ios_app(w), STUB_CRASH_REPORT="1", STUB_STALE_SIM="1")
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("the system wrote a crash report for it since it started (Demo-", p.last)
        self.assertIn(["simctl", "delete", "STALE-SIM"], w.log("xcrun"))
        w = World(self)
        p = w.tool("launch_check.py", "ios", self.ios_app(w), "--dry-run", STUB_STALE_SIM="1")
        self.assertNotIn(["simctl", "delete", "STALE-SIM"], w.log("xcrun"))
        self.assertIn("would: delete the simulator zuuba-launch-check-999999", p.stderr)

    def test_ios_uses_a_simulator_of_its_own_and_deletes_it(self):
        w = World(self)
        p = w.tool("launch_check.py", "ios", self.ios_app(w))
        self.assertEqual((p.returncode, p.last), (0, "LAUNCH_CHECK=pass"), p.stderr)
        self.assertEqual([c[1] for c in w.log("xcrun")][-1], "delete")
        dead = subprocess.Popen(["/bin/sh", "-c", "exit 0"])
        dead.wait()
        w = World(self)
        p = w.tool("launch_check.py", "ios", self.ios_app(w), STUB_APP_PID=str(dead.pid))
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("it crashed as it opened", p.last)
        self.assertEqual([c[1] for c in w.log("xcrun")][-1], "delete")
        w = World(self)
        p = w.tool("launch_check.py", "ios", self.ios_app(w), "--dry-run")
        self.assertEqual((p.returncode, p.last), (0, "DRY RUN, nothing changed"), p.stderr)
        self.assertEqual([c[1] for c in w.log("xcrun")], ["list"])   # it looked, and made no simulator
        w = World(self)
        p = w.tool("launch_check.py", "ios", self.ios_app(w, "iphoneos27.0"))
        self.assertEqual(p.returncode, 1)
        self.assertIn("built for a device", p.last)
        self.assertEqual(w.log("xcrun"), [])


NATIVE = "mobile/ios/** mobile/android/**"


def installed(w, *versions, built_from=None):
    """Store builds of these versions, made by Expo from commit A unless told otherwise."""
    w.load()
    for v in versions:
        for platform in ("IOS", "ANDROID"):
            w.world["builds"].append({"id": "store-%s-%s" % (v, platform), "platform": platform, "buildProfile": "store", "status": "FINISHED",
                                      "polls": 0, "gitCommitHash": built_from or w.A, "appVersion": v, "appBuildVersion": "1"})
    w.save()


class DirectUpdate(unittest.TestCase):
    def publish(self, w, *more, **extra):
        if not any(b["buildProfile"] == "store" and b["status"] == "FINISHED" for b in w.load()["builds"]):
            installed(w, "1.4.0", "1.3.2")
        return w.tool("direct_update.py", "publish", "--commit", w.B, "--tree", w.repo, "--message", "release B",
                      "--store-build-paths", NATIVE, *more, **extra)

    def test_no_version_is_reached_whose_store_build_lacks_what_changed_since(self):
        w = World(self)
        w.B = w.commit("B2", ("mobile/ios/Podfile", "a native part\n"))
        installed(w, "1.4.0")
        p = self.publish(w, "--stage")
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("mobile/ios/Podfile changed, which only a store build can deliver", p.last)
        self.assertIn("version 1.4.0", p.last)          # the version the commit declares is checked too
        self.assertEqual((w.eas("env:exec"), w.eas("update")), ([], []))
        w = World(self)
        installed(w, "1.4.0")
        p = self.publish(w, "--stage", "--runtimes", "1.4.0 1.2.0")
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("Expo names no finished ios store build of version 1.2.0", p.last)
        self.assertEqual(w.eas("update"), [])
        w = World(self)
        installed(w, "1.4.0", built_from=w.B)
        p = w.tool("direct_update.py", "publish", "--commit", w.B, "--tree", w.repo, "--message", "release B", "--stage")
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)    # the paths must be said
        self.assertEqual(self.publish(w, "--stage").returncode, 0)

    def test_a_staged_publish_that_did_not_finish_is_never_made_live_in_part(self):
        w = World(self)
        p = self.publish(w, "--stage", "--runtimes", "1.4.0 1.3.2", STUB_PUBLISH_FAILS_AT="3")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        p = w.tool("direct_update.py", "promote", "--message", "release B", "--server-runs", w.B)
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("1.3.2/ios, 1.3.2/android never staged", p.last)
        self.assertEqual(w.eas("update:republish"), [])
        self.assertEqual(self.publish(w, "--stage", "--runtimes", "1.4.0 1.3.2").returncode, 0)
        p = w.tool("direct_update.py", "promote", "--message", "release B", "--server-runs", w.B)
        self.assertEqual((p.returncode, len(w.eas("update:republish"))), (0, 4), p.stdout + p.stderr)

    def test_a_dry_run_packs_and_publishes_nothing(self):
        w = World(self)
        p = self.publish(w, "--stage", "--dry-run")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((w.eas("env:exec"), w.eas("update"), w.load()["updates"]), ([], [], []))
        self.assertIn("would: publish for version 1.4.0, ios, on the branch production-staged", p.stderr)

    def test_one_pack_is_staged_for_each_version_then_made_live_and_only_then_called_served(self):
        w = World(self)
        with open(os.path.join(w.repo, "mobile", "app.json")) as fh:
            before = fh.read()
        p = self.publish(w, "--stage", "--runtimes", "1.4.0 1.3.2")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(p.last.startswith("STAGED 4 updates on production-staged for 1.4.0, 1.3.2"), p.last)
        ups = w.load()["updates"]
        self.assertEqual(w.world["packs"], 1)                                   # packed once
        self.assertEqual({u["pack"] for u in ups}, {"B"})                       # from the commit's own files
        self.assertEqual(w.eas("env:exec")[0][:2], ["env:exec", "production"])  # with production's settings
        self.assertEqual([(u["runtimeVersion"], u["platform"], u["branch"]) for u in ups],
                         [(v, p_, "production-staged") for v in ("1.4.0", "1.3.2") for p_ in ("ios", "android")])
        with open(os.path.join(w.repo, "mobile", "app.json")) as fh:
            self.assertEqual(fh.read(), before)                                 # the app's own file is put back
        probe = w.tool("direct_update.py", "probe")
        self.assertEqual(probe.returncode, 3, probe.stdout)
        self.assertIn("NOT SERVED 1.4.0 ios: it is staged and was never made live", probe.lines)
        # Made live only once the server side has landed.
        p = w.tool("direct_update.py", "promote", "--message", "release B", "--server-runs", w.A)
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertEqual(w.eas("update:republish"), [])
        dry = w.tool("direct_update.py", "promote", "--message", "release B", "--server-runs", w.B, "--dry-run")
        self.assertEqual((dry.returncode, dry.last, w.eas("update:republish")), (0, "DRY RUN, nothing changed", []), dry.stderr)
        self.assertIn("would: make the staged update for 1.4.0 ios live on production", dry.stderr)
        p = w.tool("direct_update.py", "promote", "--message", "release B", "--server-runs", w.B)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        again = w.tool("direct_update.py", "promote", "--message", "release B", "--server-runs", w.B)
        self.assertEqual((again.returncode, len(w.eas("update:republish"))), (0, 4))   # running it twice sends nothing twice
        self.assertEqual({c[c.index("--group") + 1] for c in w.eas("update:republish")}, {u["group"] for u in ups})
        probe = w.tool("direct_update.py", "probe")
        self.assertEqual(probe.returncode, 0, probe.stdout + probe.stderr)
        self.assertEqual(len([line for line in probe.lines if line.startswith("SERVED ")]), 4)

    def refused(self, w, p, words):
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn(words, p.last)
        self.assertEqual((w.eas("env:exec"), w.eas("update")), ([], []))

    def test_it_never_goes_live_before_the_server_side(self):
        w = World(self)
        self.refused(w, self.publish(w, "--server-runs", w.A), "release the server side first")
        self.refused(w, self.publish(w), "say what production runs")
        p = self.publish(w, "--server-runs", w.B)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(p.last.startswith("PUBLISHED 2 updates on production for 1.4.0. Not yet known to be served"), p.last)
        self.assertEqual(w.tool("direct_update.py", "probe").returncode, 0)

    def test_it_refuses_a_staging_branch_phones_read_and_a_channel_list_it_cannot_read(self):
        w = World(self)
        w.world["channels"]["preview"] = ["production-staged"]
        w.save()
        self.refused(w, self.publish(w, "--stage"), "staging there would reach phones")
        w = World(self)
        w.world["channels"] = None
        w.save()
        self.refused(w, self.publish(w, "--stage"), "could not read which branch each channel reads")
        w = World(self)
        w.world["channels"] = {"production": ["main"]}
        w.save()
        self.refused(w, self.publish(w, "--stage"), "nobody would get this update")

    def test_it_refuses_to_pack_with_settings_that_are_not_productions(self):
        w = World(self)
        w.world["variables"] = ["SOMETHING_ELSE"]
        w.save()
        self.refused(w, self.publish(w, "--stage"), "no production setting named EXPO_PUBLIC_API_ADDRESS")
        w = World(self)
        write(w.repo, "mobile/.env.local", "EXPO_PUBLIC_API_ADDRESS=http://localhost:3000\n")
        git(w.repo, "add", "-A")
        w.B = w.commit("B2")
        self.refused(w, self.publish(w, "--stage"), ".env.local sets EXPO_PUBLIC_API_ADDRESS")
        self.assertNotIn("value-not-to-be-seen", self.publish(World(self), "--stage").stderr)

    def test_another_installed_version_is_reached_only_when_updates_go_by_the_apps_version(self):
        w = World(self, policy="fingerprint")
        self.refused(w, self.publish(w, "--stage", "--runtimes", "1.4.0 1.3.2"), "publish from a commit of that version instead")
        w = World(self)
        p = self.publish(w, "--stage", STUB_PUBLISHED_FOR="1.0.0")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("Expo published for version 1.0.0, not 1.4.0", p.last)

    def test_a_publish_that_stopped_carries_on_with_the_same_pack(self):
        w = World(self)
        p = self.publish(w, "--stage", "--runtimes", "1.4.0 1.3.2", STUB_PUBLISH_FAILS_AT="3")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("published=1.4.0/ios,1.4.0/android live=nothing", w.tool("direct_update.py", "status").last)
        p = self.publish(w, "--stage", "--runtimes", "1.4.0 1.3.2")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((w.load()["packs"], len(w.world["updates"])), (1, 4))
        self.assertIn("packed in an earlier run", p.stderr)

    def test_what_a_phone_gets_decides_not_what_was_published(self):
        def served(change):
            w = World(self)
            self.assertEqual(self.publish(w, "--server-runs", w.B).returncode, 0)
            change(w.load())
            w.save()
            return w.tool("direct_update.py", "probe")
        p = served(lambda world: world["updates"].append(dict(world["updates"][0], id="u-99")))
        self.assertEqual(p.returncode, 3, p.stdout)
        self.assertIn("NOT SERVED 1.4.0 ios: phones get u-99, not this update", p.lines[0])
        p = served(lambda world: world.update(go_back=True))
        self.assertIn("go back to the code they were installed with", p.lines[0])
        p = served(lambda world: world.update(packed_with="http://192.168.0.9:3000"))
        self.assertEqual(p.returncode, 3)
        self.assertIn("packed with the wrong settings", p.lines[0])
        w = World(self)
        p = w.tool("direct_update.py", "probe", "--runtimes", "1.3.2")
        self.assertEqual((p.returncode, p.lines), (0, ["SERVES 1.3.2 ios: nothing", "SERVES 1.3.2 android: nothing"]), p.stderr)


class Fences(unittest.TestCase):
    def test_the_example_configuration_is_one_the_tools_accept(self):
        sys.path.insert(0, TOOLS)
        import mobile
        with open(os.path.join(HERE, "..", "release", "go-live.example.json")) as fh:
            mob = mobile.mobile_config(mobile.g.load_config(None, text=fh.read()))
        self.assertEqual(mob["update"]["staging_branch"], "production-staged")
        bad = {"go_live_version": 1, "project": "demo", "mobile": dict(CONFIG["mobile"], platfroms=["ios"])}
        with self.assertRaises(mobile.Refusal) as caught:
            mobile.mobile_config(bad)
        self.assertIn("mobile.platfroms is not a setting this pack knows", str(caught.exception))

    def test_no_real_client_can_be_reached_from_these_tests(self):
        w = World(self)
        for tool in ("eas", "adb", "bundletool", "xcrun"):
            found = subprocess.run(["/bin/sh", "-c", "command -v " + tool], env=w.env, capture_output=True, text=True).stdout.strip()
            self.assertEqual(found, os.path.join(w.bin, tool))

    def test_an_access_file_others_can_read_is_refused_and_its_values_are_never_printed(self):
        w = World(self)
        home = os.path.join(w.dir, "home", ".zuuba", "demo")
        os.makedirs(home)
        path = os.path.join(home, "go-live.env")
        with open(path, "w") as fh:
            fh.write("# where this machine keeps its keys\nGO_LIVE_PLAY_KEY_PATH=%s\n" % KEYS["play.json"])
        os.chmod(path, 0o600)
        w.world["play"]["releases"] = [{"releaseName": "r", "releaseLifecycleState": "RELEASE_LIFECYCLE_STATE_PUBLISHED",
                                        "activeArtifacts": [{"versionCode": 140}]}]
        w.save()
        ask = lambda: w.tool("stores.py", "verify", "--android", "--version-code", "140", GO_LIVE_PLAY_KEY_PATH=None)   # noqa: E731
        p = ask()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotIn(KEYS["play.json"], p.stdout + p.stderr)
        os.chmod(path, 0o644)
        p = ask()
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("can be read by other users", p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
