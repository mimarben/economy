"""Cryptographic helpers for personal access tokens.

The pepper is read via ``os.getenv("API_TOKEN_PEPPER")`` — same pattern as
``EULERPOOL_API_KEY`` in the rest of the codebase.  It is never stored in
``config.py`` or any versioned file.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets


def get_pepper() -> str:
    """Return the API token pepper from the environment.

    Raises ``RuntimeError`` with a clear message when missing — the app should
    not start without it in production (``ProductionConfig.validate()`` checks
    this).
    """
    pepper = os.getenv("API_TOKEN_PEPPER")
    if not pepper:
        raise RuntimeError(
            "API_TOKEN_PEPPER is not set. "
            "Add it to your .env file, for example:\n"
            "  API_TOKEN_PEPPER=" + secrets.token_hex(32)
        )
    return pepper


def hash_token(raw_token: str) -> str:
    """Return the HMAC-SHA256 hex digest of *raw_token* keyed by the pepper."""
    return hmac.new(
        get_pepper().encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def generate_token() -> tuple[str, str, str]:
    """Create a new personal access token.

    Returns *(raw_token, prefix, token_hash)*.

    * ``raw_token`` — ``pat_`` + 32 url-safe base64 bytes (~ 48 chars).  This
      is shown to the creator **once** and never stored.
    * ``prefix`` — first 14 characters (``pat_`` + 10 base64 chars), used in
      UI lists and logs.
    * ``token_hash`` — ``HMAC-SHA256(pepper, raw_token)`` stored in the
      database.
    """
    raw = "pat_" + secrets.token_urlsafe(32)
    prefix = raw[:14]
    return raw, prefix, hash_token(raw)