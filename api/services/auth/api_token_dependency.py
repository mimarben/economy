"""FastAPI dependencies for personal-access-token authentication.

Usage::

    @router.get("/protected")
    def my_endpoint(
        auth: tuple[int, list[str]] = Depends(require_api_token),
        db: Session = Depends(get_db),
    ):
        user_id, scopes = auth
        ...

    @router.get("/write-only")
    def write_endpoint(
        auth: tuple[int, list[str]] = Depends(require_scope("write")),
    ):
        ...
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer
from sqlalchemy.orm import Session

from db.database import get_db
from models import User
from models.auth.api_token import ApiToken
from services.auth.api_token_crypto import hash_token
from services.auth.pat_scopes import enforce_pat_scope


_bearer = HTTPBearer(auto_error=False)


async def require_api_token(
    request: Request,
    credentials=Depends(_bearer),
    db: Session = Depends(get_db),
) -> tuple[int, list[str]]:
    """Validate a ``pat_...`` bearer token and return ``(user_id, scopes)``.

    Raises ``401`` when the token is missing, invalid, expired, revoked,
    or belongs to a disabled user, and ``403`` when the token lacks the
    scope required by the request method (``read`` for safe methods,
    ``write`` for mutations).
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="AUTH_TOKEN_MISSING",
        )

    raw = credentials.credentials
    if not raw.startswith("pat_"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="AUTH_TOKEN_INVALID",
        )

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

    scopes = list(token.scopes or [])
    enforce_pat_scope(scopes, request.method)

    # Best-effort update: never fail a valid request because of a write error.
    try:
        token.last_used_at = now
        db.commit()
    except Exception:
        db.rollback()

    return token.user_id, scopes


def require_scope(*scopes: str):
    """Dependency factory — require the token to have *all* given scopes.

    Example: ``require_scope("read", "write")``
    """
    def _checker(auth=Depends(require_api_token)):
        _user_id, token_scopes = auth
        for scope in scopes:
            if scope not in token_scopes:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="AUTH_INSUFFICIENT_SCOPE",
                )
        return auth
    return _checker