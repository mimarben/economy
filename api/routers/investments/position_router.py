"""Router for positions: an investment with its movements added up."""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from db.database import get_db
from schemas.investments.managed_portfolio_schema import FundTradeCreate, PortfolioOpeningCash, PortfolioOpeningCreate
from services.auth.auth_dependencies import get_current_user_id, get_current_user_role
from services.core.response_service import Response
from services.investments.managed_portfolio_service import ManagedPortfolioService
from services.investments.position_service import PositionService
from utils.i18n import _, is_message_key

router = APIRouter()
name = "positions"


def _get_service(db: Session) -> PositionService:
    """Dependency: service bound to the request session."""
    return PositionService(db)


@router.get("/positions")
def list_positions(
    refresh: bool = Query(False, description="Fetch fresh quotes (uses the market data provider)"),
    db: Session = Depends(get_db),
    user_id: Optional[int] = Depends(get_current_user_id),
    user_role: str = Depends(get_current_user_role),
):
    try:
        # Admin sees all accounts; regular users only their own
        effective_user_id = None if user_role == "administrator" else user_id
        result = _get_service(db).list_positions(
            user_id=effective_user_id, refresh=refresh
        )
        return Response.ok_data(result.model_dump(), _("POSITION_LIST"), 200, name)
    except Exception as e:
        return Response.error(_("MARKET_DATA_ERROR"), str(e), 500, name)


@router.get("/positions/{investment_id:int}")
def get_position(
    investment_id: int,
    refresh: bool = Query(False, description="Fetch a fresh quote (uses the market data provider)"),
    db: Session = Depends(get_db),
    user_id: Optional[int] = Depends(get_current_user_id),
    user_role: str = Depends(get_current_user_role),
):
    try:
        effective_user_id = None if user_role == "administrator" else user_id
        result = _get_service(db).get_position(
            investment_id, user_id=effective_user_id, refresh=refresh
        )
        return Response.ok_data(result.model_dump(), _("POSITION_FOUND"), 200, name)
    except ValueError as e:
        return Response.error(_("INVESTMENT_NOT_FOUND"), str(e), 404, name)
    except Exception as e:
        return Response.error(_("MARKET_DATA_ERROR"), str(e), 500, name)


def _ledger_error(error: ValueError):
    code = str(error)
    status = 404 if code in {"INVESTMENT_NOT_FOUND", "PORTFOLIO_TRADE_NOT_FOUND"} else 422
    return Response.error(_(code if is_message_key(code) else "VALIDATION_INVALID"), code, status, name)


@router.post("/positions/{investment_id:int}/opening")
def create_opening(investment_id: int, payload: PortfolioOpeningCreate, db: Session = Depends(get_db),
                   user_id: int = Depends(get_current_user_id), user_role: str = Depends(get_current_user_role)):
    try:
        ManagedPortfolioService(db).create_opening(investment_id, payload, None if user_role == "administrator" else user_id)
        return Response.ok_data({"investment_id": investment_id}, _("POSITION_FOUND"), 201, name)
    except ValueError as error:
        return _ledger_error(error)


@router.patch("/positions/{investment_id:int}/opening/cash")
def set_opening_cash(investment_id: int, payload: PortfolioOpeningCash, db: Session = Depends(get_db),
                     user_id: int = Depends(get_current_user_id), user_role: str = Depends(get_current_user_role)):
    try:
        ManagedPortfolioService(db).set_opening_cash(investment_id, payload.cash, None if user_role == "administrator" else user_id)
        return Response.ok_data({"investment_id": investment_id}, _("POSITION_FOUND"), 200, name)
    except ValueError as error:
        return _ledger_error(error)


@router.post("/positions/{investment_id:int}/fund-trades")
def create_fund_trade(investment_id: int, payload: FundTradeCreate, db: Session = Depends(get_db),
                      user_id: int = Depends(get_current_user_id), user_role: str = Depends(get_current_user_role)):
    return _save_fund_trade(investment_id, payload, None, db, user_id, user_role)


@router.put("/positions/{investment_id:int}/fund-trades/{trade_id:int}")
def update_fund_trade(investment_id: int, trade_id: int, payload: FundTradeCreate, db: Session = Depends(get_db),
                      user_id: int = Depends(get_current_user_id), user_role: str = Depends(get_current_user_role)):
    return _save_fund_trade(investment_id, payload, trade_id, db, user_id, user_role)


def _save_fund_trade(investment_id: int, payload: FundTradeCreate, trade_id: int | None,
                     db: Session, user_id: int, user_role: str):
    try:
        saved = ManagedPortfolioService(db).save_trade(
            investment_id, payload, None if user_role == "administrator" else user_id, trade_id,
        )
        return Response.ok_data({"id": saved}, _("POSITION_FOUND"), 200 if trade_id is not None else 201, name)
    except ValueError as error:
        return _ledger_error(error)


@router.delete("/positions/{investment_id:int}/fund-trades/{trade_id:int}")
def delete_fund_trade(investment_id: int, trade_id: int, db: Session = Depends(get_db),
                      user_id: int = Depends(get_current_user_id), user_role: str = Depends(get_current_user_role)):
    try:
        ManagedPortfolioService(db).delete_trade(investment_id, trade_id, None if user_role == "administrator" else user_id)
        return Response.ok_data({"id": trade_id}, _("POSITION_FOUND"), 200, name)
    except ValueError as error:
        return _ledger_error(error)
