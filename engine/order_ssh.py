"""Optional authenticated SSH delivery for worker messages and pending reads."""

import json
import os
import re
import subprocess
import sys

import refs
import seal
from base import fail, now_utc, out, read_json

OPS = frozenset(("resume-session", "pending", "ack"))
ALIAS = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}\Z")
MAX_WIRE = 160 * 1024
TIMEOUT_S = 8
UNAVAILABLE = (
    "connection refused", "connection timed out", "operation timed out",
    "no route to host", "network is unreachable", "could not resolve hostname",
    "connection reset by peer",
)


class SSHRejected(RuntimeError):
    """SSH or the sealed reply failed verification."""


def _alias(ctx, order):
    if order["op"] not in OPS:
        return None
    value = read_json(ctx.path("order-ssh.json")).get(order["to"])
    if value is None:
        return None
    if not isinstance(value, str) or not ALIAS.fullmatch(value):
        raise SSHRejected("invalid SSH host alias for %s" % order["to"])
    return value


def send(ctx, key, order):
    """Return whether SSH could have delivered, and its result if confirmed."""
    alias = _alias(ctx, order)
    if not alias:
        return False, None
    target = order["to"]
    request = seal.seal(key, "ssh-order/" + target, order)
    argv = ["ssh", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
            "-oClearAllForwardings=yes", "-oForwardAgent=no", "-oControlPath=none",
            "-oConnectTimeout=3", "--", alias]
    try:
        result = subprocess.run(argv, input=json.dumps(request) + "\n", text=True,
                                capture_output=True, timeout=TIMEOUT_S, env=dict(os.environ, LC_ALL="C"))
    except FileNotFoundError:
        return False, None
    except subprocess.TimeoutExpired:
        return True, None
    if result.returncode:
        error = result.stderr.lower()
        rejected = any(word in error for word in ("host key", "permission denied", "authentication"))
        if not rejected and result.returncode == 255 and any(reason in error for reason in UNAVAILABLE):
            return True, None
        raise SSHRejected("SSH delivery to %s was rejected: %s" %
                          (target, result.stderr.strip()[-350:] or "no reason returned"))
    try:
        reply = seal.unseal(key, "ssh-result/" + target, json.loads(result.stdout))
    except (ValueError, seal.Unopened) as error:
        raise SSHRejected("could not verify the SSH reply from %s" % target) from error
    if reply.get("id") != order["id"]:
        raise SSHRejected("the SSH reply from %s is for a different order" % target)
    return (False, None) if reply.get("retry_git") is True else (True, reply)


def cmd_receive(ctx, _args):
    """Restricted SSH entry point. It processes only a sealed Zuuba order."""
    import failover
    import orders

    key = orders.key(ctx)
    if not key:
        fail(orders.no_key(ctx))
    try:
        wire = sys.stdin.buffer.readline(MAX_WIRE + 1)
        if len(wire) > MAX_WIRE:
            raise ValueError("order too large")
        order = seal.unseal(key, "ssh-order/" + ctx.name, json.loads(wire))
    except (ValueError, seal.Unopened):
        fail("the SSH order was too large or did not open with this project's key")
    oid = order.get("id")
    mine = ctx.state().get("install_id")
    if (not isinstance(oid, str) or not orders.ORDER_ID.fullmatch(oid)
            or order.get("op") not in OPS or order.get("to") != ctx.name
            or not mine or order.get("to_install") != mine):
        fail("the SSH order is invalid or does not name this install")

    lock = failover.watch_lock(ctx)
    if lock is None:
        answer = {"id": oid, "retry_git": True}
    else:
        with lock:
            _, lease = refs.read(ctx.checkout, refs.LEASE, timeout=4)
            now = now_utc()
            why = orders.refusal(order, lease, now)
            answer = (orders._result(order, {"ok": False, "error": why}, refused=why)
                      if why else orders._take(ctx, order, lease, now, orders._book(ctx)))
    out(seal.seal(key, "ssh-result/" + ctx.name, answer))
