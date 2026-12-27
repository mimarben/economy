from fastapi import APIRouter, Body, Depends, Query, Request
from typing import Any
from sqlalchemy.orm import Session
from db.database import get_db
from schemas.ai.classify_schema import ClassifyRequest
from services.ai.transaction_ai_service import TransactionAIService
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
