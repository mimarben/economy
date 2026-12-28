from fastapi import APIRouter, Body, Depends, Query, Request
from typing import Any
from sqlalchemy.orm import Session
from db.database import get_db
from schemas.ai.classify_schema import ClassifyRequest
from services.ai.transaction_ai_service import TransactionAIService
from services.ai.fast_categorization_service import FastCategorizationService
from services.auth.auth_dependencies import get_current_user_id
from services.core.response_service import Response
from utils.i18n import _

router = APIRouter()
name = "transactions_ai"


@router.post("/transactions/classify")
def classify(
    payload: ClassifyRequest,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):

    try:
        print(f"Received data for classification (user_id={current_user_id}): {payload.model_dump()}")

        service = TransactionAIService(db)

        result = service.classify(payload.transactions, payload.rules)

        return Response.ok_data(result, _("CLASSIFIED"), 200, name)

    except Exception as e:
        return Response.error(_("AI_ERROR"), str(e), 500, name)


@router.post("/test-categorize")
def test_categorize(
    description: str = Body(..., embed=True),
    transaction_type: str = Body("expense", embed=True),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Quick test endpoint for fast AI categorization."""
    try:
        fast_service = FastCategorizationService(db)
        result = fast_service.categorize(description, transaction_type)
        
        return Response.ok_data(
            {"description": description, "type": transaction_type, "category_id": result},
            _("CATEGORIZED"),
            200,
            name
        )
    except Exception as e:
        return Response.error(_("AI_ERROR"), str(e), 500, name)


@router.post("/categorize")
def categorize_single(
    description: str = Body(..., embed=True),
    transaction_type: str = Body("expense", embed=True),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Categorize a single transaction using rules + fast AI fallback."""
    try:
        from services.rules.categorization_service import CategorizationService
        service = CategorizationService(db, use_fast_ai=True)
        result = service.categorize_transaction(description, transaction_type)
        
        return Response.ok_data(
            {"description": description, "type": transaction_type, "category_id": result},
            _("CATEGORIZED"),
            200,
            name
        )
    except Exception as e:
        return Response.error(_("AI_ERROR"), str(e), 500, name)
