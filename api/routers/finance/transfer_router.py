"""Router for Transfer endpoints."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _

from schemas.finance.transfer_schema import TransferCreate, TransferUpdate
from services.finance.transfer_service import TransferService
from db.database import get_db
from services.core.response_service import Response
from services.auth.auth_dependencies import get_current_user_id, get_current_user_role
from services.finance.account_service import AccountService

router = APIRouter()
NAME = "transfers"


def _get_user_account_ids(db: Session, user_id: int | None = None) -> set[int]:
    """Get all account IDs accessible by a user (or all for admin when None)."""
    if user_id is not None:
        return AccountService(db)._get_user_account_ids(user_id)
    from repositories.finance.account_repository import AccountRepository
    return {a.id for a in AccountRepository(db).get_for_wealth(None)}


def _transfer_value_error_response(error: ValueError):
    key = str(error)
    if key in {
        "TRANSFER_ACCOUNTS_NOT_RECONCILED",
        "TRANSFER_DATE_BEFORE_CHECKPOINT",
    }:
        return Response.error(_(key), key, 400, NAME)
    return Response.error(_("INVALID_DATA"), key, 400, NAME)


@router.get("/transfers")
def list_transfers(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    try:
        transfers = TransferService(db).get_all()
        effective_user_id = None if current_user_role == "administrator" else current_user_id
        user_account_ids = _get_user_account_ids(db, effective_user_id)
        # Transfer belongs to user if either from_account or to_account is user's
        transfers = [
            t for t in transfers
            if t.from_account_id in user_account_ids or t.to_account_id in user_account_ids
        ]
        return Response.ok_data(
            [transfer.model_dump() for transfer in transfers],
            _("TRANSFER_LIST"),
            200,
            NAME,
        )
    except Exception as e:
        return Response.error("DATABASE_ERROR", str(e), 500, NAME)


@router.post("/transfers")
def create(
    payload: TransferCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    try:
        data = TransferCreate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, NAME)
    try:
        effective_user_id = None if current_user_role == "administrator" else current_user_id
        # Verify the user owns at least one of the accounts involved
        user_account_ids = _get_user_account_ids(db, effective_user_id)
        if effective_user_id is not None and data.from_account_id not in user_account_ids and data.to_account_id not in user_account_ids:
            return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
        service = TransferService(db)
        result = service.create(data)
        return Response.ok_data(result.model_dump(), _("TRANSFER_CREATED"), 201, NAME)
    except ValueError as e:
        return _transfer_value_error_response(e)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, NAME)


@router.patch("/transfers/{transfer_id:int}")
def update(
    transfer_id: int,
    payload: TransferUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    try:
        # Verify ownership of existing transfer
        service = TransferService(db)
        existing = service.get_by_id(transfer_id)
        if not existing:
            return Response.error(_("TRANSFER_NOT_FOUND"), _("NONE"), 404, NAME)
        effective_user_id = None if current_user_role == "administrator" else current_user_id
        user_account_ids = _get_user_account_ids(db, effective_user_id)
        if effective_user_id is not None and existing.from_account_id not in user_account_ids and existing.to_account_id not in user_account_ids:
            return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
        result = service.update(
            transfer_id,
            TransferUpdate.model_validate(payload),
        )
        if result is None:
            return Response.error(_("TRANSFER_NOT_FOUND"), _("NONE"), 404, NAME)
        return Response.ok_data(result.model_dump(), _("TRANSFER_UPDATED"), 200, NAME)
    except ValueError as e:
        return _transfer_value_error_response(e)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, NAME)


@router.delete("/transfers/{transfer_id:int}")
def delete(
    transfer_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    try:
        service = TransferService(db)
        existing = service.get_by_id(transfer_id)
        if not existing:
            return Response.error(_("TRANSFER_NOT_FOUND"), _("NONE"), 404, NAME)
        effective_user_id = None if current_user_role == "administrator" else current_user_id
        user_account_ids = _get_user_account_ids(db, effective_user_id)
        if effective_user_id is not None and existing.from_account_id not in user_account_ids and existing.to_account_id not in user_account_ids:
            return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
        success = service.delete(transfer_id)
        if not success:
            return Response.error(_("TRANSFER_NOT_FOUND"), _("NONE"), 404, NAME)
        return Response.ok_message(_("TRANSFER_DELETED"), 204, NAME)
    except ValueError as e:
        return Response.error(_("INVALID_DATA"), str(e), 400, NAME)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, NAME)