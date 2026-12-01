"""client: the one door to the cloud's command-line client.

Every tool in this pack reaches Amazon Web Services through here and nowhere
else, so four rules hold for all of them at once:

  * Looking and changing are different calls. `look` may run only a command
    that reads (describe-, get-, list-, head-). Everything else goes through
    `change`, and `change` runs nothing unless the tool was started with the
    word that allows changes. In a plan it prints the line and hands back a
    stand-in for whatever the command would have made.
  * A failed look stops the run. Only the error a caller names as "it does not
    exist" is read as missing. Anything else is a failure: reading a failure
    as "missing" is how a second copy of a thing gets made.
  * No secret passes through. A look that would print a secret is refused in
    code, and no command this pack builds carries a secret's value.
  * A run that stops says what it had already made.

Standard library only; runs on Python 3.9.
"""

import json
import os
import re
import subprocess
import sys
import time

READS = ("describe-", "get-", "list-", "head-")
# Reads that print a secret's value. None of the tools may make them.
PRINTS_A_SECRET = {("secretsmanager", "get-secret-value"), ("ecr", "get-login-password"),
                   ("ssm", "get-parameters-by-path"), ("ssm", "get-parameters")}
ERROR = re.compile(r"An error occurred \(([^)]+)\) when calling the (\S+) operation(?: \(.*?\))?: ?(.*)", re.S)

KINDS = ("create", "change", "ensure", "delete")
WORDS = {"create": "create ", "change": "change ", "ensure": "keep   ", "delete": "DELETE "}


class CloudError(Exception):
    """The client answered with a failure."""

    def __init__(self, args, code, message):
        Exception.__init__(self, "%s: %s" % (code, message))
        self.args_, self.code, self.message = list(args), code, message


class Refused(Exception):
    """The tool will not go on, and says why. Nothing was changed by the refusal."""


class Pending(str):
    """What a command would have made, in a plan: it can be passed on to later
    lines, and anything asked of it is again something not made yet."""

    def __getitem__(self, _key):
        return self

    def get(self, _key, _default=None):
        return self

    def __iter__(self):
        return iter(())


def pending(x):
    return isinstance(x, Pending)


class Cloud:
    def __init__(self, region, access=None, apply=False, offline=False, show_commands=False, out=None):
        self.region, self.access = region, access
        self.apply, self.offline, self.show_commands = apply, offline, show_commands
        self.out = out or sys.stdout
        self.exe = os.environ.get("ZUUBA_PACK_CLIENT", "aws")
        self.pause = float(os.environ.get("ZUUBA_PACK_PAUSE_S", "10"))
        self.lines = []      # every change planned or made: (kind, what, bills, done)
        self.notes = []      # what the user must know or do; printed at the end
        self.waiting = []    # what cannot go on until something outside happens

    # --- running the client ---

    def _run(self, args):
        cmd = [self.exe] + list(args) + ["--region", self.region, "--output", "json"]
        if self.access:
            cmd += ["--profile", self.access]
        # No pager: a pager would hold the run waiting for a key. The old, one-line
        # form of an error: the code in brackets is what the tools read.
        p = subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ, AWS_PAGER="", AWS_CLI_ERROR_FORMAT="legacy"))
        if p.returncode != 0:
            m = ERROR.search(p.stderr or "")
            code = m.group(1) if m else "exit %d" % p.returncode
            message = (m.group(3) if m else (p.stderr or "")).strip().splitlines()
            raise CloudError(args, code, message[0] if message else "")
        text = p.stdout.strip()
        if not text:
            return {}
        try:
            return json.loads(text)
        except ValueError:
            return {"text": text}

    def look(self, *args, missing=()):
        """Run a command that only reads. Returns its answer, or None when the
        thing does not exist (one of the `missing` errors) or cannot exist yet."""
        args = [str(a) for a in args]
        if not args[1].startswith(READS):
            raise AssertionError("not a read: %s %s" % (args[0], args[1]))
        if (args[0], args[1]) in PRINTS_A_SECRET or "--with-decryption" in args:
            raise AssertionError("this read would print a secret: %s %s" % (args[0], args[1]))
        if self.offline or any(pending(a) for a in args):
            return None
        try:
            return self._run(args)
        except CloudError as e:
            if e.code in missing:
                return None
            raise

    def change(self, kind, what, *args, bills=None, retry=(), tries=6):
        """Make one change, or in a plan print it. `bills` says, in a few
        words, why the thing costs money even when nobody uses it."""
        assert kind in KINDS, kind
        args = [str(a) for a in args]
        if args[1].startswith(READS) or args[1] == "wait":
            raise AssertionError("not a change: %s %s" % (args[0], args[1]))
        line = {"kind": kind, "what": what, "bills": bills, "done": False}
        self.lines.append(line)
        self._say(line, args)
        if not self.apply:
            return Pending("<%s>" % what)
        for attempt in range(1, tries + 1):
            try:
                answer = self._run(args)
                line["done"] = True
                return answer
            except CloudError as e:
                # A role or a profile made a moment ago is not usable at once.
                if e.code not in retry or attempt == tries:
                    raise
                time.sleep(self.pause)

    def ask(self, *args):
        """Run a command that is not a read by its name and yet leaves nothing
        behind (asking a machine a question). Only when applying."""
        return self._run([str(a) for a in args]) if self.apply else None

    def again(self, *args):
        """Run the change just announced once more, written another way."""
        answer = self._run([str(a) for a in args])
        self.lines[-1]["done"] = True
        return answer

    def sleep(self):
        time.sleep(self.pause)

    def wait(self, what, *args, rounds=3):
        """Block until the cloud says a thing is ready. Only when applying.
        The client's own waits give up after minutes (five for a certificate,
        thirty for a database), so one is asked again, `rounds` times in all."""
        args = [str(a) for a in args]
        if not self.apply or any(pending(a) for a in args):
            self.out.write("    wait     %s\n" % what)
            return False
        self.out.write("    waiting  %s ...\n" % what)
        self.out.flush()
        for attempt in range(1, rounds + 1):
            try:
                self._run(args)
                return True
            except CloudError as e:
                if "Max attempts exceeded" not in "%s %s" % (e.code, e.message) or attempt == rounds:
                    raise

    # --- saying ---

    def _say(self, line, args):
        mark = "   [bills while idle: %s]" % line["bills"] if line["bills"] else ""
        self.out.write("    %s  %s%s\n" % (WORDS[line["kind"]], line["what"], mark))
        if self.show_commands:
            self.out.write("             %s %s\n" % (self.exe, " ".join(_shown(a) for a in args)))
        self.out.flush()

    def step(self, title):
        self.out.write("\n%s\n" % title)

    def info(self, text):
        self.out.write("    %s\n" % text)

    def note(self, text):
        self.notes.append(text)

    def wait_for(self, text):
        self.waiting.append(text)

    def count(self, kind):
        return sum(1 for line in self.lines if line["kind"] == kind)

    def made(self):
        return [line for line in self.lines if line["done"]]


def _shown(arg):
    return arg if re.match(r"^[\w@%+=:,./-]+$", arg) else "'%s'" % arg.replace("'", "'\\''")


def tags(kind, name):
    """The one tag everything this pack makes is found again by."""
    return "ResourceType=%s,Tags=[{Key=Name,Value=%s}]" % (kind, name)


def j(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True)
