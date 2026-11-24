"""Scenario tokens. The facilitator's director console seals a scenario (or a hint, or a
stakeholder action) into a token; the game-day runner unseals it in memory and runs it.

This is a seal, not security. The key is right here, and anyone who wants to can decode a
token. The point is the same as the verification track's sealed fixtures: a token doesn't show
its scenario in a search, a shell history or a glance, so the game stays a game. Decoding one
before your game day turns it into a much less useful exercise, and you're the one who loses.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import zlib

PREFIX = "GD1-"
_KEY = b"apprenticeship-incidents-gameday-seal-v1"


def _stream(nonce: bytes, n: int) -> bytes:
    out, counter = b"", 0
    while len(out) < n:
        out += hashlib.sha256(_KEY + nonce + counter.to_bytes(4, "big")).digest()
        counter += 1
    return out[:n]


def seal(obj: dict) -> str:
    nonce = os.urandom(8)
    plain = zlib.compress(json.dumps(obj, separators=(",", ":")).encode(), 9)
    body = bytes(a ^ b for a, b in zip(plain, _stream(nonce, len(plain))))
    tag = hmac.new(_KEY, nonce + body, hashlib.sha256).digest()[:8]
    return PREFIX + base64.urlsafe_b64encode(nonce + tag + body).decode().rstrip("=")


class BadToken(ValueError):
    pass


def unseal(token: str) -> dict:
    token = "".join(token.split())
    if not token.startswith(PREFIX):
        raise BadToken("that isn't a game-day token (they start with GD1-). Copy the whole token from the facilitator.")
    raw = token[len(PREFIX):]
    try:
        data = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except ValueError:
        raise BadToken("the token is damaged (not valid base64). Copy it again, all of it.") from None
    nonce, tag, body = data[:8], data[8:16], data[16:]
    if len(data) < 17 or not hmac.compare_digest(tag, hmac.new(_KEY, nonce + body, hashlib.sha256).digest()[:8]):
        raise BadToken("the token is damaged or incomplete. Copy it again, all of it.")
    return json.loads(zlib.decompress(bytes(a ^ b for a, b in zip(body, _stream(nonce, len(body))))))


def token_id(token: str) -> str:
    return hashlib.sha256("".join(token.split()).encode()).hexdigest()[:12]
