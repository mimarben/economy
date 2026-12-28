"""Scope policy for Personal Access Tokens (PAT).

Read-only HTTP methods require the ``read`` scope. Any mutating method
requires the ``write`` scope. Tokens with empty scopes fail closed.
"""

from __future__ import annotations

from fastapi import HTTPException, status

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def required_scope_for_method(method: str) -> str:
    """Return the PAT scope required for an HTTP method."""
    return "read" if method.upper() in SAFE_METHODS else "write"


def enforce_pat_scope(scopes: list[str] | tuple[str, ...] | None, method: str) -> None:
    """Raise 403 ``AUTH_INSUFFICIENT_SCOPE`` when the token lacks the scope."""
    required = required_scope_for_method(method)
    if required not in (scopes or ()):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="AUTH_INSUFFICIENT_SCOPE",
        )
