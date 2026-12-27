"""
Dual authentication dependency — accepts **either** a JWT session token (web)
**or** a Personal Access Token (``pat_...``, for scripts/brain).

Usage in existing routers: replace ``Depends(get_current_user_id)`` with
``Depends(require_jwt_or_pat)`` and adapt signature to receive a tuple::

    @router.get("/expenses")
    def list_expenses(
        auth: tuple[int, str] = Depends(require_jwt_or_pat),
        db: Session = Depends(get_db),
    ):
        user_id, source = auth  # source is "jwt" or "pat"
        ...
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from db.database import get_db
from models.auth.api_token import ApiToken
from services.auth.api_token_crypto import hash_token
from services.auth.jwt_service import decode_token
from services.auth.token_store import revoked_tokens


_bearer = HTTPBearer(auto_error=False)


async def require_jwt_or_pat(
    credentials=Depends(_bearer),
    db: Session = Depends(get_db),
) -> tuple[int, str]:
    """Return ``(user_id, auth_source)`` where *auth_source* is ``"jwt"`` or ``"pat"``.

    Tries JWT first (standard web session), then falls back to PAT.
    Raises 401 when neither works.
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="AUTH_TOKEN_MISSING",
        )

    raw = credentials.credentials

    # ── Try JWT ──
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

        return int(payload["sub"]), "jwt"

    # ── Try PAT ──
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

    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    if token.expires_at and token.expires_at < now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="AUTH_TOKEN_EXPIRED",
        )

    user = db.get(__import__("models").User, token.user_id)
    if not user or not user.active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="USER_INACTIVE",
        )

    # Best-effort last_used_at update
    try:
        token.last_used_at = now
        db.commit()
    except Exception:
        db.rollback()

    return token.user_id, "pat"