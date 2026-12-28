from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from db.database import get_db
from models import User
from models.auth.api_token import ApiToken
from services.auth.api_token_crypto import hash_token
from services.auth.jwt_service import decode_token
from services.auth.pat_scopes import enforce_pat_scope
from services.auth.token_store import revoked_tokens


_bearer_scheme = HTTPBearer(auto_error=False)


def require_access_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> dict:
    """JWT or PAT — returns a payload dict with ``sub``, ``role``, etc.

    * JWT → decoded payload as-is (scopes are not used).
    * PAT → synthetic payload (``sub`` = user id, ``role`` = ``"user"``).
      The token must have ``read`` for GET/HEAD/OPTIONS and ``write`` for
      any mutating method; otherwise the request fails with 403.
    """
    payload = _require_token(credentials, "access", db)
    if payload.get("source") == "pat":
        enforce_pat_scope(payload.get("scopes"), request.method)
    return payload


def require_jwt_access_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> dict:
    """Require a web-session JWT; PATs are rejected with 403.

    Used by token-management and account-password routes, which must never
    be callable with a machine token.
    """
    payload = _require_token(credentials, "access", db)
    if payload.get("source") == "pat":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="AUTH_JWT_REQUIRED",
        )
    return payload


def get_current_jwt_user_id(token: dict = Depends(require_jwt_access_token)) -> int:
    """User id from a web-session JWT (PATs rejected)."""
    return int(token["sub"])


def require_refresh_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict:
    return _require_token(credentials, "refresh")


def get_current_user_id(token: dict = Depends(require_access_token)) -> int:
    """User id from the already-validated access token."""
    return int(token["sub"])


def get_current_user_role(token: dict = Depends(require_access_token)) -> str:
    """Role claim from the already-validated access token ('' if absent)."""
    return token.get("role", "")


def require_role(*roles: str):
    """Dependency factory: allow only tokens whose role claim is in `roles`."""

    def _checker(token: dict = Depends(require_access_token)) -> dict:
        if token.get("role") not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="AUTH_FORBIDDEN",
            )
        return token

    return _checker


def _require_token(
    credentials: HTTPAuthorizationCredentials | None,
    token_type: str,
    db: Session | None = None,
) -> dict:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="AUTH_TOKEN_MISSING",
            headers={"WWW-Authenticate": "Bearer"},
        )

    raw = credentials.credentials

    # ── PAT path ──
    if raw.startswith("pat_"):
        if db is None:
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
        try:
            token.last_used_at = now
            db.commit()
        except Exception:
            db.rollback()
        return {
            "sub": str(token.user_id),
            "role": "user",
            "source": "pat",
            "scopes": token.scopes or [],
        }

    # ── JWT path ──
    try:
        payload = decode_token(raw, token_type)
    except InvalidTokenError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="AUTH_TOKEN_INVALID",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    if revoked_tokens.is_revoked(payload.get("jti", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="AUTH_TOKEN_REVOKED",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload
