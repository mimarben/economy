"""
Replacement for ``require_access_token`` that accepts **both** JWT and PAT.

Swap in ``_protected_routers`` to make every existing endpoint accept
Personal Access Tokens without changing any router code.

The returned dict matches the JWT payload shape so consumers like
``get_current_user_id`` and ``get_current_user_role`` keep working.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from db.database import get_db
from models import User
from models.auth.api_token import ApiToken
from services.auth.api_token_crypto import hash_token
from services.auth.jwt_service import decode_token
from services.auth.token_store import revoked_tokens


_bearer = HTTPBearer(auto_error=False)


async def require_access_token_or_pat(
    credentials=Depends(_bearer),
    db: Session = Depends(get_db),
) -> dict:
    """Returns a JWT-like payload dict — works with ``get_current_user_id`` et al.

    For JWT tokens: returns the decoded payload as-is.
    For PAT tokens: returns a synthetic payload with ``sub``, ``role``, ``source``.
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="AUTH_TOKEN_MISSING",
        )

    raw = credentials.credentials

    # ── JWT path ──
    if not raw.startswith("pat_"):
        try:
            payload = decode_token(raw, "access")
        except InvalidTokenError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="AUTH_TOKEN_INVALID",
            )

        if revoked_tokens.is_revoked(payload.get("jti", "")):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="AUTH_TOKEN_REVOKED",
            )

        return payload

    # ── PAT path ──
    token_hash = hash_token(raw)
    token: ApiToken | None = (
        db.query(ApiToken)
        .filter(
            ApiToken.token_hash == token_hash,
            ApiToken.revoked_at.is_(None),
        )
        .first()
    )

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="AUTH_TOKEN_INVALID",
        )

    now = datetime.now(timezone.utc)
    if token.expires_at and token.expires_at < now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="AUTH_TOKEN_EXPIRED",
        )

    user = db.get(User, token.user_id)
    if not user or not user.active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="USER_INACTIVE",
        )

    # Best-effort last_used_at
    try:
        token.last_used_at = now
        db.commit()
    except Exception:
        db.rollback()

    # Synthetic payload matching JWT shape
    return {
        "sub": str(token.user_id),
        "role": "user",  # PAT tokens don't carry roles; enforce via scopes separately
        "source": "pat",
        "scopes": token.scopes or [],
    }