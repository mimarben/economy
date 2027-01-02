from fastapi import APIRouter, Body, Depends, Query, Request
from typing import Any
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _

from schemas.imports.import_schema import BulkImportRequest
from services.imports.import_service import ImportService
from services.auth.auth_dependencies import get_current_user_id
from db.database import get_db
from services.core.response_service import Response


router = APIRouter()
name = "imports"


def get_selected_account_id(request: Request) -> int | None:
    """Extract selected account ID from request headers or query."""
    # Try to get from query param or header
    selected_account = request.query_params.get("selected_account_id") or \
                      request.headers.get("X-Selected-Account")
    if selected_account:
        try:
            return int(selected_account)
        except (ValueError, TypeError):
            pass
    return None


@router.post("/imports/transactions/bulk")
def import_transactions_bulk(
    payload: BulkImportRequest,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    selected_account_id: int | None = None,
):
    """
    Import multiple expenses and incomes atomically.

    If any item fails format or fk validation, none are persisted.
    The current user id is passed through so that ownership of the
    linked expenses / incomes / accounts can be verified.
    
    Transferencias:
    - amount < 0: traspaso saliente DE la cuenta seleccionada
    - amount >= 0: traspaso entrante A la cuenta seleccionada
    - La cuenta contraparte se especifica en transfer_counterparty_account_id
      (transfer_account_id is also accepted for older clients).
    """
    try:
        data = BulkImportRequest.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)

    try:
        service = ImportService(db)
        result = service.import_transactions_atomic(
            data, 
            user_id=current_user_id,
            selected_account_id=selected_account_id
        )
        return Response.ok_data(
            result,
            _("TRANSACTIONS_IMPORTED"),
            201,
            name
        )
    except ValueError as e:
        return Response.error(_("FK_ERROR"), str(e), 400, name)
    except Exception as e:
        db.rollback()
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)
