"""Service for InvestmentLog: the movements of a position."""
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from sqlalchemy.orm import Session
from repositories.investments.investment_log_repository import InvestmentLogRepository
from repositories.investments.investment_instrument_repository import InvestmentInstrumentRepository
from repositories.investments.investment_repository import InvestmentRepository
from repositories.investments.managed_portfolio_repository import ManagedPortfolioRepository
from schemas.investments.investment_log_schema import InvestmentLogCreate, InvestmentLogRead, InvestmentLogUpdate, InvestmentTransferCreate
from models import ActionEnum, Investment, InvestmentLog
from models.investments.instrument_model import AssetClassEnum
from models.investments.investment_log_model import LogOriginEnum
from services.core.base_service import BaseService
from services.finance.account_balance_service import AccountBalanceService
from services.investments.market_quote_service import _currency_code
from services.investments.position_calculator import (
    BUY,
    DEPOSIT,
    DIVIDEND,
    FEE,
    HOLD,
    MILLI,
    SELL,
    TRANSFER,
    WITHDRAW,
    Movement,
    PositionMetrics,
    action_key,
    calculate,
    is_calculated_trade_amount,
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
_TRANSFER_PREFIX = "instrument-transfer:"


class InvestmentLogService(BaseService[InvestmentLog, InvestmentLogRead, InvestmentLogCreate, InvestmentLogUpdate]):
    """Saves movements and bank valuations of a position.

    The user enters what the bank shows (units, price, commission); the
    amount is calculated here when not given, and a sale can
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
        if data.investment_instrument_id is not None:
            self.instrument_leg_repository.lock_by_ids([data.investment_instrument_id])
        self._validate_instrument_leg(data.investment_id, data.investment_instrument_id)
        if action_key(data.action) in (BUY, SELL, TRANSFER):
            self._ensure_no_later_transfer(data.investment_id, data.investment_instrument_id, data.date)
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
        # Recalculate the account balance to reflect this investment movement
        try:
            AccountBalanceService(self.db).recalculate(investment.account_id)
        except Exception:
            logger.warning(
                "Could not recalculate balance for account %s after creating log %s",
                investment.account_id, obj.id,
            )
        return self.read_schema.model_validate(obj)

    def update(self, id: int, data: InvestmentLogUpdate) -> Optional[InvestmentLogRead]:
        current = self.repository.get_by_id(id)
        if current is None:
            return None
        if (current.external_ref or "").startswith(_TRANSFER_PREFIX):
            raise ValueError("TRANSFER_EDIT_UNSUPPORTED")
        changes = data.model_dump(exclude_unset=True)
        payload = {
            field: changes[field] if field in changes else getattr(current, field)
            for field in _MERGE_FIELDS
        }
        self.instrument_leg_repository.lock_by_ids([
            leg_id for leg_id in (current.investment_instrument_id, payload["investment_instrument_id"])
            if leg_id is not None
        ])
        if action_key(current.action) in (BUY, SELL, TRANSFER):
            self._ensure_no_later_transfer(current.investment_id, current.investment_instrument_id, current.date, current.id)
        if "invested_amount" not in changes and changes.keys() & {"action", "quantity", "price_per_unit", "fees"}:
            fee_changed = (
                "fees" in changes and payload["fees"] != current.fees
                and action_key(payload["action"]) in (BUY, SELL)
                and payload["quantity"] is not None and payload["price_per_unit"] is not None
            )
            if fee_changed or is_calculated_trade_amount(
                action_key(current.action), current.quantity, current.price_per_unit, current.fees,
                current.invested_amount,
            ):
                payload["invested_amount"] = None
        investment = self._investment(payload["investment_id"])
        self._validate_instrument_leg(
            payload["investment_id"], payload["investment_instrument_id"]
        )
        if action_key(payload["action"]) in (BUY, SELL, TRANSFER):
            self._ensure_no_later_transfer(
                payload["investment_id"], payload["investment_instrument_id"], payload["date"], id,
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

    def create_transfer(self, data: InvestmentTransferCreate) -> list[InvestmentLogRead]:
        legs = self.instrument_leg_repository.lock_by_ids([data.source_leg_id, data.target_leg_id])
        source = legs.get(data.source_leg_id)
        target = legs.get(data.target_leg_id)
        if not source or not target or source.id == target.id or source.instrument_id == target.instrument_id:
            raise ValueError("TRANSFER_INSTRUMENTS_INVALID")
        source_position = self._investment(source.investment_id)
        target_position = self._investment(target.investment_id)
        if (
            source_position.account_id != target_position.account_id
            or _currency_code(source_position.currency) != _currency_code(target_position.currency)
            or (source_position.parent_investment_id or source_position.id)
            != (target_position.parent_investment_id or target_position.id)
        ):
            raise ValueError("TRANSFER_INSTRUMENTS_INVALID")

        source_logs = [
            log for log in self.repository.get_by_investment(source.investment_id)
            if log.investment_instrument_id == source.id
        ]
        target_logs = [
            log for log in self.repository.get_by_investment(target.investment_id)
            if log.investment_instrument_id == target.id
        ]
        if any(
            log.date > data.date and action_key(log.action) in (BUY, SELL, TRANSFER)
            for log in source_logs + target_logs
        ):
            raise ValueError("TRANSFER_LATER_MOVEMENTS")
        previous = [log for log in source_logs if log.date <= data.date]
        before, _ = calculate(previous)
        if before.units is None or before.units < data.source_quantity:
            raise ValueError("INSUFFICIENT_UNITS")
        if before.avg_price is None or before.incomplete_count or any(
            action_key(log.action) == TRANSFER and log.quantity > 0 and log.price_per_unit is None
            for log in previous if log.quantity is not None
        ):
            raise ValueError("TRANSFER_COST_UNKNOWN")
        price = (before.avg_price * data.source_quantity / data.target_quantity).quantize(
            _UNIT_STEP, rounding=ROUND_HALF_UP,
        )
        if not 0 < price < _UNIT_LIMIT:
            raise ValueError("INVALID_TRADE_AMOUNT")
        if abs(price * data.target_quantity - before.avg_price * data.source_quantity) > Decimal("0.005"):
            raise ValueError("TRANSFER_COST_PRECISION")
        reference = f"{_TRANSFER_PREFIX}{uuid4()}"
        result = []
        for leg, position, quantity, unit_price in (
            (source, source_position, -data.source_quantity, before.avg_price),
            (target, target_position, data.target_quantity, price),
        ):
            obj = InvestmentLog(
                date=data.date, action=ActionEnum.TRANSFER, investment_id=position.id,
                investment_instrument_id=leg.id, quantity=quantity,
                price_per_unit=unit_price, external_ref=reference, note=data.note,
                origin=LogOriginEnum.MANUAL, currency=_currency_code(position.currency),
            )
            result.append(self.repository.create(obj))
        self.db.commit()
        return [self.read_schema.model_validate(row) for row in result]

    def delete(self, id: int) -> bool:
        current = self.repository.get_by_id(id)
        if current is None:
            return False
        account_id: int | None = None
        if current.investment_id is not None:
            inv = self.investment_repository.get_by_id(current.investment_id)
            if inv is not None:
                account_id = inv.account_id
        reference = current.external_ref or ""
        if reference.startswith(_TRANSFER_PREFIX):
            pair = self.repository.get_by_external_ref(reference)
            if len(pair) != 2:
                raise ValueError("TRANSFER_PAIR_INVALID")
            self.instrument_leg_repository.lock_by_ids([
                row.investment_instrument_id for row in pair if row.investment_instrument_id is not None
            ])
            for row in pair:
                self._ensure_no_later_units(row.investment_id, row.investment_instrument_id, row.date, row.id)
            for row in pair:
                row.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)
        else:
            if current.investment_instrument_id is not None:
                self.instrument_leg_repository.lock_by_ids([current.investment_instrument_id])
            if action_key(current.action) in (BUY, SELL, TRANSFER):
                self._ensure_no_later_transfer(current.investment_id, current.investment_instrument_id, current.date, current.id)
            self.repository.delete(id)
        self.db.commit()
        if account_id is not None:
            try:
                AccountBalanceService(self.db).recalculate(account_id)
            except Exception:
                logger.warning(
                    "Could not recalculate balance for account %s after deleting log %s",
                    account_id, id,
                )
        return True

    def _ensure_no_later_transfer(self, investment_id, leg_id, day, id=0) -> None:
        if any(
            log.investment_instrument_id == leg_id
            and (log.external_ref or "").startswith(_TRANSFER_PREFIX)
            and (log.date, log.id) > (day, id)
            for log in self.repository.get_by_investment(investment_id)
        ):
            raise ValueError("TRANSFER_LATER_MOVEMENTS")

    def _ensure_no_later_units(self, investment_id, leg_id, day, id) -> None:
        if any(
            log.investment_instrument_id == leg_id
            and action_key(log.action) in (BUY, SELL, TRANSFER)
            and (log.date, log.id) > (day, id)
            for log in self.repository.get_by_investment(investment_id)
        ):
            raise ValueError("TRANSFER_LATER_MOVEMENTS")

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
            if not (
                self._has_managed_portfolio_instrument(investment.id)
                or self.investment_repository.has_group_members(investment.id)
            ):
                raise ValueError("DEPOSIT_MANAGED_ONLY")

        if action in (BUY, SELL) and given_amount is not None and (quantity is None) != (price is None):
            divisor = price if quantity is None else quantity
            commission = fees or Decimal(0)
            gross = given_amount - commission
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
        if action == HOLD and price is not None:
            if quantity is None and before.units is not None and before.units > 0:
                quantity = before.units
            if current_value is None and quantity is not None:
                current_value = (quantity * price).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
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
            amount = trade_amount(action, quantity, price, fees, given_amount, MILLI)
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
