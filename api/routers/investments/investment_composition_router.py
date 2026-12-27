"""API endpoints for instrument compositions."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from db.database import get_db
from models import AccountUser, Account, Investment, InvestmentInstrument
from schemas.investments.investment_composition_schema import CompositionUpsertRequest
from services.auth.auth_dependencies import get_current_user_id, get_current_user_role
from services.core.response_service import Response
from services.investments.investment_composition_service import InvestmentCompositionService
from utils.i18n import _


router = APIRouter()
name = "investment_compositions"

# NOTE: InvestmentComposition is catalog-level (per instrument) — it has no
# user_id. Ownership is indirect via Instrument → InvestmentInstrument →
# Investment → Account → AccountUser. Write endpoints check that the user
# owns at least one investment using the target instrument.


def _service(db: Session) -> InvestmentCompositionService:
    return InvestmentCompositionService(db)


def _user_investment_ids(db: Session, user_id: int) -> set[int]:
    """Return IDs of investments the user owns through account linkage."""
    stmt = select(Investment.id).join(
        Account, Investment.account_id == Account.id
    ).join(
        AccountUser, AccountUser.account_id == Account.id
    ).where(AccountUser.user_id == user_id)
    return set(db.execute(stmt).scalars().all())


def _user_owns_instrument(db: Session, instrument_id: int, user_id: int) -> bool:
    """Check if the user has at least one investment using this instrument."""
    inv_ids = _user_investment_ids(db, user_id)
    if not inv_ids:
        return False
    stmt = select(InvestmentInstrument.id).where(
        InvestmentInstrument.investment_id.in_(inv_ids),
        InvestmentInstrument.instrument_id == instrument_id,
    )
    return db.execute(stmt).first() is not None


def _instrument_of_investment(
    db: Session, investment_id: int, user_id: int | None = None
) -> int | None:
    """The instrument held by a position (None when it has none)."""
    if user_id is not None:
        inv_ids = _user_investment_ids(db, user_id)
        if investment_id not in inv_ids:
            return None
    investment = db.get(Investment, investment_id)
    if investment is None or investment.deleted_at is not None:
        return None
    return investment.instrument_id


# ======================
# Composition of an instrument (canonical routes)
# ======================

@router.get("/instruments/{instrument_id:int}/composition")
def get_current(
    instrument_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    try:
        result = _service(db).get_current(instrument_id)
    except ValueError as error:
        return Response.error(_("INSTRUMENT_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_data(
        [item.model_dump() for item in result],
        _("INVESTMENT_COMPOSITION_FOUND"),
        200,
        name,
    )


@router.get("/instruments/{instrument_id:int}/composition/history")
def get_history(
    instrument_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    try:
        result = _service(db).get_history(instrument_id)
    except ValueError as error:
        return Response.error(_("INSTRUMENT_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_data(
        [item.model_dump() for item in result],
        _("INVESTMENT_COMPOSITION_LIST"),
        200,
        name,
    )


@router.put("/instruments/{instrument_id:int}/composition")
def replace(
    instrument_id: int,
    payload: CompositionUpsertRequest,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    # Ownership: instrument composition is catalog-level, but write ops check
    # user owns an investment using this instrument (admin bypass)
    if current_user_role != "administrator" and not _user_owns_instrument(db, instrument_id, current_user_id):
        return Response.error(_("INSTRUMENT_NOT_FOUND"), _("NONE"), 404, name)
    try:
        result = _service(db).upsert_composition(instrument_id, payload)
        return Response.ok_data(
            result.model_dump(),
            _("INVESTMENT_COMPOSITION_UPDATED"),
            200,
            name,
        )
    except ValueError as error:
        return Response.error(_("VALIDATION_ERROR"), str(error), 400, name)


@router.delete("/instruments/{instrument_id:int}/composition")
def delete_current(
    instrument_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    # Ownership: instrument composition is catalog-level, but write ops check
    # user owns an investment using this instrument (admin bypass)
    if current_user_role != "administrator" and not _user_owns_instrument(db, instrument_id, current_user_id):
        return Response.error(_("INVESTMENT_COMPOSITION_NOT_FOUND"), _("NONE"), 404, name)
    deleted = _service(db).delete_current(instrument_id)
    if not deleted:
        return Response.error(_("INVESTMENT_COMPOSITION_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_message(_("INVESTMENT_COMPOSITION_DELETED"), 204, name)


# ======================
# Position-scoped aliases (the composition of the instrument it holds)
# ======================

@router.get("/investments/{investment_id:int}/composition")
def get_current_by_investment(
    investment_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    instrument_id = _instrument_of_investment(db, investment_id, current_user_id)
    if instrument_id is None:
        return Response.error(_("INVESTMENT_COMPOSITION_NOT_FOUND"), _("NONE"), 404, name)
    return get_current(instrument_id, db, current_user_id)


@router.get("/investments/{investment_id:int}/composition/history")
def get_history_by_investment(
    investment_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    instrument_id = _instrument_of_investment(db, investment_id, current_user_id)
    if instrument_id is None:
        return Response.error(_("INVESTMENT_COMPOSITION_NOT_FOUND"), _("NONE"), 404, name)
    return get_history(instrument_id, db, current_user_id)


@router.put("/investments/{investment_id:int}/composition")
def replace_by_investment(
    investment_id: int,
    payload: CompositionUpsertRequest,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    instrument_id = _instrument_of_investment(db, investment_id, current_user_id)
    if instrument_id is None:
        return Response.error(_("INVESTMENT_COMPOSITION_NOT_FOUND"), _("NONE"), 404, name)
    return replace(instrument_id, payload, db, current_user_id, current_user_role)


@router.delete("/investments/{investment_id:int}/composition")
def delete_current_by_investment(
    investment_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    instrument_id = _instrument_of_investment(db, investment_id, current_user_id)
    if instrument_id is None:
        return Response.error(_("INVESTMENT_COMPOSITION_NOT_FOUND"), _("NONE"), 404, name)
    return delete_current(instrument_id, db, current_user_id, current_user_role)


@router.post("/investment-compositions/validate")
def validate_draft(
    payload: CompositionUpsertRequest,
    current_user_id: int = Depends(get_current_user_id),
):
    # Ownership: validation is stateless and does not touch the database.
    result = InvestmentCompositionService.validate_draft(
        [item.weight for item in payload.items]
    )
    return Response.ok_data(result, _("VALIDATION_OK"), 200, name)
