"""
Analysis endpoints — aggregated financial data for the investment brain.

All endpoints accept **Personal Access Tokens** (``pat_...``) as well as
regular JWT session tokens, so external scripts and the brain can consume
them without a browser session.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from db.database import get_db
from models import User
from services.auth.api_token_dependency import require_api_token
from services.core.response_service import Response


router = APIRouter(prefix="/analysis", tags=["Analysis"])
_name = "analysis"


@router.get("/ping")
def ping(auth=Depends(require_api_token)):
    """Quick smoke test — returns the authenticated user id."""
    user_id, scopes = auth
    return Response.ok_data(
        {"user_id": user_id, "scopes": scopes, "message": "Token works!"},
        "analysis.pong",
        200,
        _name,
    )