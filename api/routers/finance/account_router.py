"""Router for Account endpoints following ISP - Dependency Inversion Principle."""
from fastapi import APIRouter, Body, Depends, Query, Request
from typing import Any
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _

from models.finance.account_model import Account
from schemas.finance.account_schema import AccountCreate, AccountReconcile, AccountUpdate

from schemas.core.export_schema import export_schema

from services.finance.account_service import AccountService
from services.finance.account_balance_service import AccountBalanceService
from services.core.response_service import Response
from services.logs.logger_service import setup_logger
from services.auth.auth_dependencies import get_current_user_id, get_current_user_role

from db.database import get_db


router = APIRouter()
NAME = "accounts"


def _get_service(db: Session) -> AccountService:
    """Dependency: service bound to the request session."""
    return AccountService(db)


@router.post("/accounts")
def create(payload: AccountCreate, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id)):
    """Create a new account."""
    try:
        data = AccountCreate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, NAME)

    try:
        service = _get_service(db)
        # Asignar al usuario actual si no se especificaron otros usuarios
        if not data.user_ids:
            data.user_ids = [current_user_id]
        elif current_user_id not in data.user_ids:
            data.user_ids.append(current_user_id)
        result = service.create(data)
        return Response.ok_data(result.model_dump(), _("ACCOUNT_CREATED"), 201, NAME)
    except ValueError as e:
        return Response.error(_("INVALID_DATA"), str(e), 400, NAME)
    except Exception as e:
        logger = setup_logger(NAME or "default_error_source")
        logger.exception("Unhandled error in create %s: %s", NAME, str(e))
        return Response.error(_("INTERNAL_ERROR"), _("UNEXPECTED_ERROR"), 500, NAME)


@router.get("/accounts/{id_account:int}")
def get_by_id(id_account: int, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    """Get a single account by ID."""
    try:
        service = _get_service(db)
        # Admin bypass: administrators can access any account
        if current_user_role != "administrator" and not service.is_user_owner(id_account, current_user_id):
            return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
        result = service.get_by_id(id_account)
        if not result:
            return Response.error(_("ACCOUNT_NOT_FOUND"), _("NONE"), 404, NAME)
        return Response.ok_data(result.model_dump(), _("ACCOUNT_FOUND"), 200, NAME)
    except Exception as e:
        logger = setup_logger(NAME or "default_error_source")
        logger.exception("Unhandled error in create %s: %s", NAME, str(e))
        return Response.error(_("INTERNAL_ERROR"), _("UNEXPECTED_ERROR"), 500, NAME)


@router.get("/accounts")
def list_all(db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    """Get all accounts for the current user (admin: all accounts)."""
    try:
        service = _get_service(db)
        results = service.get_for_wealth(user_id=None if current_user_role == "administrator" else current_user_id)

        return Response.ok_data(
            [r.model_dump() for r in results],
            _("ACCOUNT_LIST"),
            200,
            NAME
        )
    except Exception as e:
        logger = setup_logger(NAME or "default_error_source")
        logger.exception("Unhandled error in create %s: %s", NAME, str(e))
        return Response.error(_("INTERNAL_ERROR"), _("UNEXPECTED_ERROR"), 500, NAME)


@router.patch("/accounts/{id_account:int}")
def update(id_account: int, payload: AccountUpdate, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    """Update an account."""
    try:
        data = AccountUpdate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, NAME)

    try:
        service = _get_service(db)
        # Ownership: admin bypass
        if current_user_role != "administrator" and not service.is_user_owner(id_account, current_user_id):
            return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
        result = service.update(id_account, data)

        if not result:
            return Response.error(_("ACCOUNT_NOT_FOUND"), _("NONE"), 404, NAME)

        return Response.ok_data(result.model_dump(), _("ACCOUNT_UPDATED"), 200, NAME)
    except ValueError as e:
        return Response.error(_("INVALID_DATA"), str(e), 400, NAME)
    except Exception as e:
        logger = setup_logger(NAME or "default_error_source")
        logger.exception("Unhandled error in create %s: %s", NAME, str(e))
        return Response.error(_("INTERNAL_ERROR"), _("UNEXPECTED_ERROR"), 500, NAME)


@router.get("/accounts/{id_account:int}/balance-history")
def balance_history(id_account: int, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    service = AccountService(db)
    if current_user_role != "administrator" and not service.is_user_owner(id_account, current_user_id):
        return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
    if not service.get_by_id(id_account):
        return Response.error(_("ACCOUNT_NOT_FOUND"), _("NONE"), 404, NAME)
    history = AccountBalanceService(db).history(id_account)
    return Response.ok_data(
        [entry.model_dump() for entry in history],
        _("ACCOUNT_FOUND"),
        200,
        NAME,
    )


@router.post("/accounts/{id_account:int}/reconcile-balance")
def reconcile_balance(
    id_account: int,
    payload: AccountReconcile,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    try:
        data = AccountReconcile.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, NAME)

    try:
        service = AccountService(db)
        if current_user_role != "administrator" and not service.is_user_owner(id_account, current_user_id):
            return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
        result = service.reconcile(id_account, data)
    except ValueError as e:
        return Response.error(_("INVALID_DATA"), str(e), 400, NAME)
    if not result:
        return Response.error(_("ACCOUNT_NOT_FOUND"), _("NONE"), 404, NAME)
    return Response.ok_data(result.model_dump(), _("ACCOUNT_UPDATED"), 200, NAME)


@router.post("/accounts/{id_account:int}/recalculate-balance")
def recalculate_balance(
    id_account: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    """Recalculate the account balance from its checkpoint + movements.

    For investment accounts, this includes expenses, incomes, savings
    (term deposits) and investment cash flows (buys, sells, dividends...).
    """
    from services.finance.account_balance_service import AccountBalanceService
    try:
        service = AccountService(db)
        if current_user_role != "administrator" and not service.is_user_owner(id_account, current_user_id):
            return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
        balance = AccountBalanceService(db).recalculate(id_account)
        if balance is None:
            return Response.error(
                _("INVALID_DATA"),
                "La cuenta no está reconciliada. Concilia primero el saldo.",
                400,
                NAME,
            )
        return Response.ok_data(
            {"balance": float(balance)},
            "Saldo recalculado correctamente.",
            200,
            NAME,
        )
    except ValueError as e:
        return Response.error(_("INVALID_DATA"), str(e), 400, NAME)
    except Exception as e:
        logger = setup_logger(NAME or "default_error_source")
        logger.exception("Error recalculating balance for account %s", id_account)
        return Response.error(_("INTERNAL_ERROR"), str(e), 500, NAME)


@router.delete("/accounts/{id_account:int}")
def delete(id_account: int, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    """Delete an account."""
    try:
        service = _get_service(db)
        if current_user_role != "administrator" and not service.is_user_owner(id_account, current_user_id):
            return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
        success = service.delete(id_account)

        if not success:
            return Response.error(_("ACCOUNT_NOT_FOUND"), _("NONE"), 404, NAME)

        return Response.ok_message(_("ACCOUNT_DELETED"), 204, NAME)
    except Exception as e:
        logger = setup_logger(NAME or "default_error_source")
        logger.exception("Unhandled error in create %s: %s", NAME, str(e))
        return Response.error(_("INTERNAL_ERROR"), _("UNEXPECTED_ERROR"), 500, NAME)


@router.get("/meta/account")
def get_meta():
    return export_schema(AccountCreate)
