"""Service for InvestmentLog: the movements of a position."""
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from sqlalchemy.orm import Session
from repositories.investments.investment_log_repository import InvestmentLogRepository
from repositories.investments.investment_instrument_repository import InvestmentInstrumentRepository
from repositories.investments.investment_repository import InvestmentRepository
from repositories.investments.managed_portfolio_repository import ManagedPortfolioRepository
from schemas.investments.investment_log_schema import InvestmentLogCreate, InvestmentLogRead, InvestmentLogUpdate
from models import Investment, InvestmentLog
from models.investments.instrument_model import AssetClassEnum
from models.investments.investment_log_model import LogOriginEnum
from services.core.base_service import BaseService
from services.investments.market_quote_service import _currency_code
from services.investments.position_calculator import (
    BUY,
    CENT,
    DEPOSIT,
    DIVIDEND,
    FEE,
    HOLD,
    SELL,
    TRANSFER,
    WITHDRAW,
    Movement,
    PositionMetrics,
    action_key,
    calculate,
    movement_amount,
    to_decimal,
    trade_amount,
    validate_movement,
)
from services.logs.logger_service import setup_logger

logger = setup_logger("investment_log_service")

_MERGE_FIELDS = (
    "date", "action", "investment_id", "investment_instrument_id", "quantity", "price_per_unit",
    "fees", "invested_amount", "current_value", "note", "origin",
)
_UNIT_STEP = Decimal("0.00000001")
_UNIT_LIMIT = Decimal("10000000000")


class InvestmentLogService(BaseService[InvestmentLog, InvestmentLogRead, InvestmentLogCreate, InvestmentLogUpdate]):
    """Saves movements and bank valuations of a position.

    The user enters what the bank shows (units, price, commission); the
    charged/paid amount is calculated here when not given, and a sale can
    never take out more units than the position holds.
    """

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=InvestmentLog,
            repository=InvestmentLogRepository(db),
            read_schema=InvestmentLogRead
        )
        self.investment_repository = InvestmentRepository(db)
        self.instrument_leg_repository = InvestmentInstrumentRepository(db)

    def create(self, data: InvestmentLogCreate) -> InvestmentLogRead:
        investment = self._investment(data.investment_id)
        self._validate_instrument_leg(data.investment_id, data.investment_instrument_id)
        previous_logs = [
            log for log in self.repository.get_by_investment(data.investment_id)
            if log.date <= data.date
        ]
        if data.investment_instrument_id is not None:
            previous_logs = [
                log for log in previous_logs
                if log.investment_instrument_id == data.investment_instrument_id
            ]
        before, _ = calculate(previous_logs)
        values = self._movement_values(
            {field: getattr(data, field) for field in _MERGE_FIELDS},
            investment,
            before=before,
        )
        self._validate_portfolio_movement(investment, values)
        obj = InvestmentLog(**values)
        obj = self.repository.create(obj)
        self.db.commit()
        return self.read_schema.model_validate(obj)

    def update(self, id: int, data: InvestmentLogUpdate) -> Optional[InvestmentLogRead]:
        current = self.repository.get_by_id(id)
        if current is None:
            return None

        changes = data.model_dump(exclude_unset=True)
        payload = {
            field: changes[field] if field in changes else getattr(current, field)
            for field in _MERGE_FIELDS
        }
        if "invested_amount" not in changes and changes.keys() & {"action", "quantity", "price_per_unit", "fees"}:
            calculated = movement_amount(
                action_key(current.action), current.quantity, current.price_per_unit, current.fees, None,
            )
            if calculated is not None and current.invested_amount in (
                calculated, calculated.quantize(CENT, rounding=ROUND_HALF_UP),
            ):
                payload["invested_amount"] = None
        investment = self._investment(payload["investment_id"])
        self._validate_instrument_leg(
            payload["investment_id"], payload["investment_instrument_id"]
        )
        others = [
            log for log in self.repository.get_by_investment(payload["investment_id"])
            if (log.date, log.id) < (payload["date"], id)
        ]
        if payload["investment_instrument_id"] is not None:
            others = [
                log for log in others
                if log.investment_instrument_id == payload["investment_instrument_id"]
            ]
        before, _ = calculate(others)
        values = self._movement_values(payload, investment, before=before)
        self._validate_portfolio_movement(investment, values)
        for key, value in values.items():
            setattr(current, key, value)
        self.db.flush()
        self.db.commit()
        return self.read_schema.model_validate(current)

    # ======================
    # INTERNALS
    # ======================

    def _investment(self, investment_id) -> Investment:
        investment = self.investment_repository.get_by_id(investment_id)
        if investment is None:
            raise ValueError("INVESTMENT_NOT_FOUND")
        return investment

    def _validate_instrument_leg(
        self, investment_id: int, investment_instrument_id: Optional[int]
    ) -> None:
        if investment_instrument_id is None:
            return
        leg = self.instrument_leg_repository.get_by_id(investment_instrument_id)
        if (
            leg is None
            or leg.deleted_at is not None
            or leg.investment_id != investment_id
        ):
            raise ValueError("INVESTMENT_INSTRUMENT_MISMATCH")

    def _has_managed_portfolio_instrument(self, investment_id: int) -> bool:
        return any(
            leg.instrument is not None
            and leg.instrument.deleted_at is None
            and leg.instrument.asset_class == AssetClassEnum.MANAGED_PORTFOLIO
            for leg in self.instrument_leg_repository.get_by_investment(investment_id)
        )

    def _validate_portfolio_movement(self, investment: Investment, values: dict) -> None:
        if action_key(values["action"]) not in (BUY, SELL, TRANSFER):
            return
        if self.investment_repository.has_group_members(investment.id):
            raise ValueError("PORTFOLIO_RECORD_TRADE_BY_FUND")
        if not self._has_managed_portfolio_instrument(investment.id):
            return
        openings = ManagedPortfolioRepository(self.db).get_openings([investment.id])
        if openings and values["date"] > openings[0].date:
            raise ValueError("PORTFOLIO_RECORD_TRADE_BY_FUND")

    def _movement_values(
        self, payload: dict, investment: Investment, before: PositionMetrics
    ) -> dict:
        """Validate the movement and fill what the user does not type:
        the amount and the currency (always the position's)."""
        action = action_key(payload["action"])
        quantity = to_decimal(payload.get("quantity"))
        price = to_decimal(payload.get("price_per_unit"))
        fees = to_decimal(payload.get("fees"))
        given_amount = to_decimal(payload.get("invested_amount"))
        current_value = to_decimal(payload.get("current_value"))

        if action in (DEPOSIT, WITHDRAW):
            if not self._has_managed_portfolio_instrument(investment.id):
                raise ValueError("DEPOSIT_MANAGED_ONLY")

        if action in (BUY, SELL) and given_amount is not None and (quantity is None) != (price is None):
            divisor = price if quantity is None else quantity
            commission = fees or Decimal(0)
            gross = given_amount - commission if action == BUY else given_amount + commission
            if divisor is None or divisor <= 0 or gross <= 0:
                raise ValueError("INVALID_TRADE_AMOUNT")
            value = gross / divisor
            if value >= _UNIT_LIMIT:
                raise ValueError("INVALID_TRADE_AMOUNT")
            inferred = value.quantize(_UNIT_STEP, rounding=ROUND_HALF_UP)
            if not 0 < inferred < _UNIT_LIMIT:
                raise ValueError("INVALID_TRADE_AMOUNT")
            if quantity is None:
                quantity = inferred
            else:
                price = inferred

        movement = Movement(
            date=payload.get("date"),
            action=action,
            quantity=quantity,
            price_per_unit=price,
            fees=fees,
            amount=given_amount,
            current_value=current_value,
        )
        validate_movement(movement, before)

        amount = None
        if action in (BUY, SELL) and quantity is not None and price is not None:
            amount = trade_amount(action, quantity, price, fees, given_amount)
        elif action in (DEPOSIT, WITHDRAW, DIVIDEND, FEE):
            amount = given_amount
        return {
            "date": payload.get("date"),
            "action": payload["action"],
            "investment_id": payload["investment_id"],
            "investment_instrument_id": payload.get("investment_instrument_id"),
            "quantity": quantity if action in (BUY, SELL, TRANSFER, HOLD) else None,
            "price_per_unit": price if action in (BUY, SELL, TRANSFER, HOLD) else None,
            "fees": fees if action in (BUY, SELL, DIVIDEND) else None,
            "invested_amount": amount,
            "current_value": current_value if action == HOLD else None,
            "note": payload.get("note"),
            "origin": payload.get("origin") or LogOriginEnum.MANUAL,
            "currency": _currency_code(investment.currency),
        }
