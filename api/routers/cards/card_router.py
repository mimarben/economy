"""Router for Card endpoints following ISP."""
from fastapi import APIRouter, Body, Depends, Query, Request
from typing import Any
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _
from schemas.cards.card_schema import CardBase, CardCreate, CardUpdate
from schemas.core.export_schema import export_schema

from services.cards.card_service import CardService
from services.core.response_service import Response
from services.logs.logger_service import setup_logger
from services.auth.auth_dependencies import get_current_user_id, get_current_user_role
from services.finance.account_service import AccountService

from db.database import get_db

router = APIRouter()
NAME = "cards"

def _get_service(db: Session) -> CardService:
    """Dependency: service bound to the request session."""
    return CardService(db)


def _get_account_service(db: Session) -> AccountService:
    """Dependency: account service bound to the request session."""
    return AccountService(db)


def _get_user_account_ids(db: Session, user_id: int) -> set[int]:
    """Get all account IDs accessible by a user."""
    return AccountService(db)._get_user_account_ids(user_id)


@router.post("/cards")
def create(payload: CardCreate, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    try:
        data = CardCreate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, NAME)

    try:
        # Verify the account belongs to the user (admin bypass)
        if current_user_role != "administrator":
            user_account_ids = _get_user_account_ids(db, current_user_id)
            if data.account_id not in user_account_ids:
                return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
        service = _get_service(db)
        result = service.create(data)
        return Response.ok_data(result.model_dump(), _("CARD_CREATED"), 201, NAME)
    except Exception as e:
        logger = setup_logger(NAME or "default_error_card")
        logger.exception("Unhandled error in create %s: %s", NAME, str(e))
        return Response.error(_("INTERNAL_ERROR"), _("UNEXPECTED_ERROR"), 500, NAME)


@router.get("/cards/{card_id:int}")
def get_by_id(card_id: int, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    service = _get_service(db)
    result = service.get_by_id(card_id)

    if not result:
        return Response.error(_("CARD_NOT_FOUND"), _("NONE"), 404, NAME)

    # Ownership check: card's account must belong to user (admin bypass)
    if current_user_role != "administrator":
        user_account_ids = _get_user_account_ids(db, current_user_id)
        if result.account_id not in user_account_ids:
            return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)

    return Response.ok_data(result.model_dump(), _("CARD_FOUND"), 200, NAME)


@router.get("/cards")
def list_all(request: Request, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    service = _get_service(db)

    filters = dict(request.query_params)

    if "account_id" in filters:
        filters["account_id"] = int(filters["account_id"])

    results = service.search(**filters) if filters else service.get_all()

    # Filter results to only those belonging to the user's accounts (admin bypass)
    if current_user_role != "administrator":
        user_account_ids = _get_user_account_ids(db, current_user_id)
        results = [r for r in results if r.account_id in user_account_ids]

    return Response.ok_data([r.model_dump() for r in results], _("CARD_LIST"), 200, NAME)


@router.patch("/cards/{card_id:int}")
def update(card_id: int, payload: CardUpdate, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    try:
        data = CardUpdate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, NAME)

    try:
        service = _get_service(db)
        existing = service.get_by_id(card_id)
        if not existing:
            return Response.error(_("CARD_NOT_FOUND"), _("NONE"), 404, NAME)

        # Ownership check: card's account must belong to user (admin bypass)
        if current_user_role != "administrator":
            user_account_ids = _get_user_account_ids(db, current_user_id)
            target_account_id = data.account_id if data.account_id is not None else existing.account_id
            if target_account_id not in user_account_ids:
                return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)

        result = service.update(card_id, data)

        if not result:
            return Response.error(_("CARD_NOT_FOUND"), _("NONE"), 404, NAME)

        return Response.ok_data(result.model_dump(), _("CARD_UPDATED"), 200, NAME)

    except Exception as e:
        logger = setup_logger(NAME or "default_error_card")
        logger.exception("Unhandled error in update %s: %s", NAME, str(e))
        return Response.error(_("INTERNAL_ERROR"), _("UNEXPECTED_ERROR"), 500, NAME)


@router.delete("/cards/{card_id:int}")
def delete(card_id: int, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    try:
        service = _get_service(db)
        existing = service.get_by_id(card_id)
        if not existing:
            return Response.error(_("CARD_NOT_FOUND"), _("NONE"), 404, NAME)

        # Ownership check: card's account must belong to user (admin bypass)
        if current_user_role != "administrator":
            user_account_ids = _get_user_account_ids(db, current_user_id)
            if existing.account_id not in user_account_ids:
                return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)

        success = service.delete(card_id)

        if not success:
            return Response.error(_("CARD_NOT_FOUND"), _("NONE"), 404, NAME)

        return Response.ok_message(_("CARD_DELETED"), 204, NAME)

    except Exception as e:
        logger = setup_logger(NAME or "default_error_card")
        logger.exception("Unhandled error in delete %s: %s", NAME, str(e))
        return Response.error(_("INTERNAL_ERROR"), _("UNEXPECTED_ERROR"), 500, NAME)


@router.get("/meta/card")
def get_card_meta():
    return export_schema(CardBase)