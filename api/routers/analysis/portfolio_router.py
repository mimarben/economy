"""
Analysis endpoints — aggregated financial data for the investment brain.

These endpoints are authenticated with **Personal Access Tokens** (``pat_...``)
via ``require_api_token`` so external scripts and the brain can consume them
without a browser session. The token needs the ``read`` scope for GET calls.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from db.database import get_db
from models import User, UserRoleEnum
from services.auth.api_token_dependency import require_api_token
from services.core.response_service import Response
from services.investments.position_service import PositionService
from services.summaries.wealth_analysis_service import WealthAnalysisService
from services.summaries.wealth_summary_service import WealthSummaryService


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


@router.get("/snapshot")
def snapshot(
    refresh: bool = Query(False, description="Fetch fresh market quotes"),
    auth=Depends(require_api_token),
    db: Session = Depends(get_db),
):
    """Read-only snapshot bundle for the investment brain.

    Requires a PAT with the ``read`` scope. If the token owner is an
    administrator, the snapshot includes every account/owner (so the brain
    can build Miguel, Silvia and Carla in one call); other users only get
    their own data.
    """
    user_id, _scopes = auth
    user = db.get(User, user_id)
    is_admin = bool(user and user.role == UserRoleEnum.ADMIN)
    effective_user_id = None if is_admin else user_id
    generated_at = datetime.now(timezone.utc).replace(tzinfo=None)

    wealth_summary = WealthSummaryService(db).get_summary(effective_user_id)
    wealth_analysis = WealthAnalysisService(db).get_analysis(effective_user_id)
    positions = PositionService(db).list_positions(
        user_id=effective_user_id,
        refresh=refresh,
    )

    return Response.ok_data(
        {
            "generated_at": generated_at,
            "scope": "all" if is_admin else "own",
            "owner_user_id": user_id,
            "currency": "EUR",
            "wealth_summary": wealth_summary.model_dump(),
            "wealth_analysis": wealth_analysis.model_dump(),
            "positions": positions.model_dump(),
        },
        "SUMMARY_FOUND",
        200,
        _name,
    )