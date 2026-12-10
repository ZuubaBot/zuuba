"""seal: what one of the owner's machines puts on a shared ref for another,
readable and writable by those machines alone.

The code host carries the refs, and anyone who can read the repository can
read them, so a document goes there sealed: encrypted, then authenticated, with
a key only the owner's machines can make. The chat channel's driver derives it
from the channel's secret, which `zuuba up` saves on each machine and which
never goes to the code host (`shared_key`); the engine never sees the secret.

Encrypt, then authenticate, with the standard library alone:
  project key   HMAC-SHA256(shared key, "zuuba orders " + project slug)
  enc, auth     HMAC-SHA256(project key, a label of its own for each)
  keystream     HMAC-SHA256(enc, nonce || counter, 32-bit big-endian), block after block
  tag           HMAC-SHA256(auth, "v1" || nonce || ciphertext), checked before anything is decrypted
A document is {"v": 1, "sealed": base64(nonce || ciphertext || tag)} with a
fresh 16-byte random nonce each time. What is sealed names the ref it was
written for, so a document copied to another ref does not open there.
"""

import base64
import binascii
import hashlib
import hmac
import json
import os

VERSION = 1
NONCE = 16
TAG = 32


class Unopened(ValueError):
    """Not a document sealed with this key for this ref, or one changed since."""


def project_key(shared, slug):
    """The key one project's machines seal with, from the chat channel's shared key."""
    return hmac.new(shared, b"zuuba orders " + slug.encode("utf-8"), hashlib.sha256).digest()


def _sub(key, label):
    return hmac.new(key, label, hashlib.sha256).digest()


def _keystream(enc, nonce, size):
    blocks = (hmac.new(enc, nonce + n.to_bytes(4, "big"), hashlib.sha256).digest() for n in range((size + 31) // 32))
    return b"".join(blocks)[:size]


def _xor(data, stream):
    if not data:
        return b""
    return (int.from_bytes(data, "big") ^ int.from_bytes(stream, "big")).to_bytes(len(data), "big")


def _tag(auth, nonce, cipher):
    return hmac.new(auth, b"v1" + nonce + cipher, hashlib.sha256).digest()


def seal(key, ref, data):
    """`data` (a dict) as a sealed document for `ref`."""
    enc, auth = _sub(key, b"zuuba seal enc"), _sub(key, b"zuuba seal auth")
    nonce = os.urandom(NONCE)
    plain = json.dumps({"ref": ref, "data": data}, sort_keys=True).encode("utf-8")
    cipher = _xor(plain, _keystream(enc, nonce, len(plain)))
    return {"v": VERSION, "sealed": base64.b64encode(nonce + cipher + _tag(auth, nonce, cipher)).decode("ascii")}


def unseal(key, ref, doc):
    """The dict a sealed document for `ref` holds. Raises Unopened for anything
    else; nothing is decrypted before the tag is checked."""
    if not isinstance(doc, dict) or doc.get("v") != VERSION or not isinstance(doc.get("sealed"), str):
        raise Unopened("it is not sealed")
    try:
        raw = base64.b64decode(doc["sealed"].encode("ascii"), validate=True)
    except (ValueError, binascii.Error):
        raise Unopened("it is not sealed")
    if len(raw) < NONCE + TAG:
        raise Unopened("it is too short to be sealed")
    nonce, cipher, tag = raw[:NONCE], raw[NONCE:-TAG], raw[-TAG:]
    enc, auth = _sub(key, b"zuuba seal enc"), _sub(key, b"zuuba seal auth")
    if not hmac.compare_digest(tag, _tag(auth, nonce, cipher)):
        raise Unopened("it was not sealed with this project's key, or it was changed")
    try:
        body = json.loads(_xor(cipher, _keystream(enc, nonce, len(cipher))).decode("utf-8"))
    except ValueError:
        raise Unopened("what it holds is not readable")
    if not isinstance(body, dict) or body.get("ref") != ref or not isinstance(body.get("data"), dict):
        raise Unopened("it was sealed for another ref")
    return body["data"]
