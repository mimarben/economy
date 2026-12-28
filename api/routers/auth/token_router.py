"""Personal Access Token management — create, list, revoke.

Every endpoint here requires a **JWT session** (web login), not an API token.
API tokens are how *other* apps authenticate; they cannot manage themselves.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from db.database import get_db
from models.auth.api_token import ApiToken
from schemas.auth.api_token_schema import (
    ApiTokenCreate,
    ApiTokenCreated,
    ApiTokenSummary,
)
from services.auth.auth_dependencies import get_current_jwt_user_id as get_current_user_id
from services.auth.api_token_crypto import generate_token
from services.core.response_service import Response


router = APIRouter(prefix="/me/tokens", tags=["API Tokens"])
_name = "api_tokens"


@router.post("")
def create_token(
    payload: ApiTokenCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    """Create a new personal access token.

    The raw token is returned **only once** in this response.  Store it
    securely — it will never be shown again.
    """
    raw, prefix, token_hash = generate_token()

    expires_at: datetime | None = None
    if payload.expires_in_days is not None:
        expires_at = datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)

    token = ApiToken(
        user_id=user_id,
        name=payload.name,
        prefix=prefix,
        token_hash=token_hash,
        scopes=payload.scopes,
        expires_at=expires_at,
    )
    db.add(token)
    db.commit()
    db.refresh(token)

    return Response.ok_data(
        ApiTokenCreated(
            id=token.id,
            name=token.name,
            prefix=token.prefix,
            scopes=token.scopes,
            expires_at=token.expires_at,
            token=raw,  # ← única oportunidad
            created_at=token.created_at,
        ).model_dump(),
        "api_token.created",
        201,
        _name,
    )


@router.get("")
def list_tokens(
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    """List all non-deleted tokens for the current user.

    The response **never** includes the raw token or its hash — only the
    ``prefix`` that identifies it.
    """
    tokens = (
        db.query(ApiToken)
        .filter(ApiToken.user_id == user_id, ApiToken.deleted_at.is_(None))
        .order_by(ApiToken.created_at.desc())
        .all()
    )
    now = datetime.now(timezone.utc)
    result: list[dict] = []
    for t in tokens:
        if t.revoked_at:
            status = "revoked"
        elif t.expires_at and t.expires_at < now:
            status = "expired"
        else:
            status = "active"
        result.append(
            ApiTokenSummary(
                id=t.id,
                name=t.name,
                prefix=t.prefix,
                scopes=t.scopes,
                expires_at=t.expires_at,
                revoked_at=t.revoked_at,
                last_used_at=t.last_used_at,
                created_at=t.created_at,
                status=status,
            ).model_dump()
        )
    return Response.ok_data(result, "api_token.list", 200, _name)


@router.delete("/{token_id:int}")
def revoke_token(
    token_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    """Revoke a token immediately.  Existing bearers lose access at the next request."""
    token: ApiToken | None = (
        db.query(ApiToken)
        .filter(
            ApiToken.id == token_id,
            ApiToken.user_id == user_id,
            ApiToken.deleted_at.is_(None),
            ApiToken.revoked_at.is_(None),
        )
        .first()
    )
    if not token:
        return Response.error("api_token.not_found", "NONE", 404, _name)

    token.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return Response.ok_message("api_token.revoked", 200, _name)