"""testkit_readers: stand-ins for the tools the readers read.

No test here reaches a real service. Amazon's command-line client is a fake
`aws` on PATH that answers from a list of rules and logs every call. A tool
reached over HTTP is a server on this machine's loopback address that answers
from a function and records every request.
"""

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.parse

PACK = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(PACK))

# The fake client. aws.json holds rules, first match wins:
#   {"match": [first words], "has": [text somewhere in the arguments],
#    "out": printed as JSON, "err": printed on stderr, "code": exit status}
# or "seq": a list of such answers, given one per call, the last one repeating.
STUB_AWS = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "aws.log"), "a") as f:
    f.write(json.dumps({"args": args, "profile": os.environ.get("AWS_PROFILE"), "pager": os.environ.get("AWS_PAGER")}) + "\n")
with open(os.path.join(d, "aws.json")) as f:
    rules = json.load(f)
joined = "\n".join(args)
for i, rule in enumerate(rules):
    if args[:len(rule["match"])] == rule["match"] and all(h in joined for h in rule.get("has", [])):
        answers = rule.get("seq") or [rule]
        counter = os.path.join(d, "aws-rule-%d.count" % i)
        n = int(open(counter).read()) if os.path.exists(counter) else 0
        with open(counter, "w") as f:
            f.write(str(n + 1))
        a = answers[min(n, len(answers) - 1)]
        if a.get("err"):
            sys.stderr.write(a["err"] + "\n")
        if "out" in a:
            print(json.dumps(a["out"]))
        sys.exit(a.get("code", 0))
sys.stderr.write("stand-in aws: no rule for %s\n" % args)
sys.exit(97)
'''

ACCOUNT = "stand-in-account"   # not shaped like a real one, on purpose
WHO = {"match": ["sts", "get-caller-identity"],
       "out": {"UserId": "stand-in-user", "Account": ACCOUNT, "Arn": "arn:aws:iam::%s:user/reader" % ACCOUNT}}


def tmp(case, prefix="zuuba-readers-"):
    d = tempfile.TemporaryDirectory(prefix=prefix)
    case.addCleanup(d.cleanup)
    return os.path.realpath(d.name)


class Result:
    def __init__(self, p):
        self.status, self.stdout, self.stderr = p.returncode, p.stdout, p.stderr
        try:
            self.json = json.loads(p.stdout)
        except ValueError:
            self.json = None

    def __repr__(self):
        return "exit %s\n%s\n%s" % (self.status, self.stdout, self.stderr)


def clean_env():
    env = dict(os.environ)
    for key in list(env):
        if key.startswith(("ZUUBA_", "STUB_", "AWS_")):
            del env[key]
    return env


class Box:
    """A machine: a fake `aws` first on PATH, and a folder for what a test writes."""

    def __init__(self, case, rules=()):
        self.dir = tmp(case)
        self.bin = os.path.join(self.dir, "bin")
        os.makedirs(self.bin)
        path = os.path.join(self.bin, "aws")
        with open(path, "w") as fh:
            fh.write(STUB_AWS)
        os.chmod(path, 0o755)
        self.rules(list(rules))
        self.env = dict(clean_env(), PATH="%s:%s" % (self.bin, os.environ["PATH"]), STUB_DIR=self.dir)

    def rules(self, rules):
        with open(os.path.join(self.dir, "aws.json"), "w") as fh:
            json.dump(rules, fh)

    def file(self, name, text, mode=0o600):
        path = os.path.join(self.dir, name)
        with open(path, "w") as fh:
            fh.write(text)
        os.chmod(path, mode)
        return path

    def run(self, script, *args, **env):
        p = subprocess.run([sys.executable, os.path.join(PACK, script)] + [str(a) for a in args],
                           env=dict(self.env, **env), capture_output=True, text=True, cwd=self.dir)
        return Result(p)

    def calls(self, *first):
        """Every call the fake client took, or those that begin with `first`."""
        path = os.path.join(self.dir, "aws.log")
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            rows = [json.loads(line) for line in fh if line.strip()]
        return [r for r in rows if r["args"][:len(first)] == list(first)]

    def option(self, call, name):
        args = call["args"]
        return args[args.index(name) + 1]


class Server:
    """A tool reached over HTTP, on the loopback address. `answer(method, path,
    query, body, headers)` returns (status, JSON) or (status, JSON, headers)."""

    def __init__(self, case, answer):
        self.requests = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _serve(self):
                url = urllib.parse.urlsplit(self.path)
                query = urllib.parse.parse_qs(url.query, keep_blank_values=True)
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                body = json.loads(raw) if raw else None
                outer.requests.append({"method": self.command, "path": url.path, "query": query, "body": body,
                                       "auth": self.headers.get("Authorization")})
                got = answer(self.command, url.path, query, body, self.headers)
                status, payload, heads = (got + ({},))[:3]
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for key, value in heads.items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _serve

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()

        def stop():
            self.httpd.shutdown()
            self.httpd.server_close()
        case.addCleanup(stop)
