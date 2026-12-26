"""Per-holder wealth analysis: accounts, savings and investments split by owner.

Every account belongs to one or more titulares. Shared accounts are divided
equally between their owners so the sum of the holder pages equals the real
patrimony (each account counted once, never once per holder).
"""
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Mapping, Sequence

from sqlalchemy.orm import Session

from models.core.enums import CurrencyEnum
from repositories.finance.account_repository import AccountRepository
from repositories.savings.saving_repository import SavingRepository
from schemas.summaries.summary_schema import (
    AllocationBreakdown,
    HolderAccountAnalysis,
    HolderAnalysis,
    HolderDeposit,
    HolderInvestment,
    WealthAnalysisResponse,
    WealthTotals,
)
from services.investments.position_service import PositionService

ZERO = Decimal("0")
CENT = Decimal("0.01")
ONE = Decimal("1")
HUNDRED = Decimal("100")
ALL_BUCKETS = ("equity", "fixed_income", "mixed", "other", "cash", "deposits")
INVESTMENT_BUCKETS = ("equity", "fixed_income", "mixed", "other")


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def _enum_value(value, default: str = "") -> str:
    if value is None:
        return default
    return str(value.value if hasattr(value, "value") else value)


def _currency(value) -> str:
    return _enum_value(value, "EUR") or "EUR"


def _full_name(user) -> str:
    parts = [user.name, user.surname1, getattr(user, "surname2", None)]
    return " ".join(str(part).strip() for part in parts if part not in (None, ""))


def _split_even(amount: Decimal, owner_ids: Sequence[int]) -> dict[int, Decimal]:
    """Split an amount in cents; leftover cents go to the first owners."""
    if not owner_ids:
        return {}
    total_cents = int((_money(amount) * HUNDRED).quantize(ONE, rounding=ROUND_HALF_UP))
    sign = -1 if total_cents < 0 else 1
    absolute = abs(total_cents)
    base, remainder = divmod(absolute, len(owner_ids))
    return {
        owner_id: Decimal(sign * (base + (1 if index < remainder else 0))) / HUNDRED
        for index, owner_id in enumerate(owner_ids)
    }


def _split_by_weights(amount: Decimal, weights: Mapping[str, Decimal]) -> dict[str, Decimal]:
    """Split a rounded amount proportionally, keeping the exact cents total."""
    positive = {
        key: Decimal(str(weight))
        for key, weight in weights.items()
        if weight is not None and Decimal(str(weight)) > ZERO
    }
    total_weight = sum(positive.values(), ZERO)
    if not positive or total_weight <= ZERO:
        return {}

    total_cents = int((_money(amount) * HUNDRED).quantize(ONE, rounding=ROUND_HALF_UP))
    sign = -1 if total_cents < 0 else 1
    absolute = abs(total_cents)
    raw = {key: Decimal(absolute) * weight / total_weight for key, weight in positive.items()}
    floors = {key: int(value) for key, value in raw.items()}
    remainder = absolute - sum(floors.values())
    order = sorted(
        positive,
        key=lambda key: (raw[key] - floors[key], positive[key], key),
        reverse=True,
    )
    for index in range(remainder):
        floors[order[index % len(order)]] += 1
    return {
        key: Decimal(sign * floors[key]) / HUNDRED
        for key in positive
    }


def _classify_investment(name: str | None, category: str | None, asset_class: str | None) -> str:
    """Map an instrument to a simple asset-allocation bucket."""
    asset = _enum_value(asset_class).upper()
    text = " ".join(part for part in (name, category) if part).lower()
    category_text = (category or "").lower()

    if asset == "STOCK":
        return "equity"
    if asset == "BOND":
        return "fixed_income"
    if asset == "CRYPTO":
        return "other"
    if any(token in text for token in (
        "gold", "oro", "commodit", "materia prima", "bitcoin", "btc", "cripto", "crypto",
    )):
        return "other"
    if any(token in text for token in (
        "ibond", "bono", "bond", "renta fija", "fixed income", "garantizado",
        "monetario", "money market",
    )):
        return "fixed_income"
    if any(token in text for token in (
        "msci", "s&p", "equity", "acciones", "index", "global", "europe",
        "emerging", "japan", "small-cap", "small cap", "world", "real estate",
        "inmobiliario", "variable",
    )):
        return "equity"
    if any(token in text for token in (
        "permanente", "mixto", "mixta", "balanced", "equilibrado",
    )):
        return "mixed"
    if "plan de pensiones" in category_text:
        return "mixed"
    if asset in {"FUND", "ETF", "MANAGED_PORTFOLIO"}:
        return "mixed"
    return "other"


class WealthAnalysisService:
    def __init__(self, db: Session):
        self.db = db
        self.account_repository = AccountRepository(db)
        self.saving_repository = SavingRepository(db)
        self.position_service = PositionService(db)

    def get_analysis(self, user_id: int | None = None) -> WealthAnalysisResponse:
        accounts = self.account_repository.get_for_wealth(user_id)
        account_ids = {account.id for account in accounts}

        deposits_by_account: dict[int, list] = defaultdict(list)
        for saving in self.saving_repository.active_term_deposits(account_ids):
            if _currency(saving.currency) == "EUR":
                deposits_by_account[saving.account_id].append(saving)

        position_list = self.position_service.list_positions(user_id=user_id)
        children_by_parent: dict[int, list] = defaultdict(list)
        for position in position_list.positions:
            if position.parent_investment_id is not None:
                children_by_parent[position.parent_investment_id].append(position)

        positions_by_account: dict[int, list] = defaultdict(list)
        unvalued_by_account: dict[int, int] = defaultdict(int)
        for position in position_list.positions:
            if position.parent_investment_id is not None:
                continue
            if position.account_id not in account_ids:
                continue
            if position.position_status != "ACTIVE":
                continue
            if _currency(position.currency) == "EUR" and position.value is not None:
                positions_by_account[position.account_id].append(position)
            else:
                unvalued_by_account[position.account_id] += 1

        holder_state: dict[int, dict] = {}

        def holder_for(user) -> dict:
            state = holder_state.get(user.id)
            if state is None:
                state = {
                    "user_id": user.id,
                    "key": str(user.id),
                    "name": _full_name(user),
                    "first_name": user.name,
                    "account_count": 0,
                    "shared_account_count": 0,
                    "cash": ZERO,
                    "deposits": ZERO,
                    "investments": ZERO,
                    "invested": ZERO,
                    "gain": ZERO,
                    "allocation": {bucket: ZERO for bucket in ALL_BUCKETS},
                    "accounts": [],
                    "holdings": [],
                    "deposits_list": [],
                    "unreconciled_accounts": 0,
                    "unvalued_positions": 0,
                }
                holder_state[user.id] = state
            return state

        global_totals = {
            "cash": ZERO,
            "deposits": ZERO,
            "investments": ZERO,
            "investment_items": 0,
            "unreconciled_accounts": 0,
            "unvalued_positions": 0,
        }
        global_allocation = {bucket: ZERO for bucket in ALL_BUCKETS}

        for account in accounts:
            account_users = sorted(account.users, key=lambda item: item.id)
            owner_ids = [user.id for user in account_users]
            owner_names = [_full_name(user) for user in account_users]
            owner_label = " + ".join(owner_names) if owner_names else "Sin propietario"
            share_pct = (
                (HUNDRED / Decimal(len(owner_ids))).quantize(CENT)
                if owner_ids else ZERO
            )
            currency = _currency(account.currency)
            wealth_type = _enum_value(account.wealth_type, "bank") or "bank"

            cash = (
                _money(account.balance)
                if account.balance_reconciled
                and account.balance is not None
                and currency == "EUR"
                and wealth_type != "investment"
                else ZERO
            )

            deposit_entries: list[tuple] = []
            account_deposits = ZERO
            for saving in deposits_by_account.get(account.id, []):
                amount = _money(saving.amount)
                account_deposits += amount
                deposit_entries.append((saving, amount))

            position_entries: list[tuple] = []
            account_investments = ZERO
            for position in positions_by_account.get(account.id, []):
                value = _money(position.value)
                weights = self._bucket_weights(position, children_by_parent)
                buckets = _split_by_weights(value, weights)
                if not buckets:
                    buckets = {self._classify_position(position): value}
                account_investments += value
                position_entries.append((position, value, buckets))

            global_totals["cash"] += cash
            global_totals["deposits"] += account_deposits
            global_totals["investments"] += account_investments
            global_totals["investment_items"] += len(position_entries)
            global_totals["unreconciled_accounts"] += int(not account.balance_reconciled)
            global_totals["unvalued_positions"] += unvalued_by_account.get(account.id, 0)
            global_allocation["cash"] += cash
            global_allocation["deposits"] += account_deposits
            for _position, _value, buckets in position_entries:
                for bucket, amount in buckets.items():
                    global_allocation[bucket] += amount

            if not owner_ids:
                continue

            cash_split = _split_even(cash, owner_ids)
            deposits_split_total = {owner_id: ZERO for owner_id in owner_ids}
            deposit_splits = []
            for saving, amount in deposit_entries:
                split = _split_even(amount, owner_ids)
                for owner_id, part in split.items():
                    deposits_split_total[owner_id] += part
                deposit_splits.append((saving, amount, split))

            investments_split_total = {owner_id: ZERO for owner_id in owner_ids}
            investment_splits = []
            for position, value, buckets in position_entries:
                value_split = _split_even(value, owner_ids)
                invested_total = _money(position.net_contributed or ZERO)
                invested_split = _split_even(invested_total, owner_ids)
                bucket_splits = {
                    bucket: _split_even(amount, owner_ids)
                    for bucket, amount in buckets.items()
                    if amount != ZERO
                }
                for owner_id, part in value_split.items():
                    investments_split_total[owner_id] += part
                investment_splits.append((
                    position, value, buckets, value_split,
                    invested_total, invested_split, bucket_splits,
                ))

            account_total = cash + account_deposits + account_investments

            for user in account_users:
                owner_id = user.id
                state = holder_for(user)
                state["account_count"] += 1
                if len(owner_ids) > 1:
                    state["shared_account_count"] += 1
                state["unreconciled_accounts"] += int(not account.balance_reconciled)
                state["unvalued_positions"] += unvalued_by_account.get(account.id, 0)

                cash_share = cash_split.get(owner_id, ZERO)
                deposits_share = deposits_split_total.get(owner_id, ZERO)
                investments_share = investments_split_total.get(owner_id, ZERO)
                state["cash"] += cash_share
                state["deposits"] += deposits_share
                state["investments"] += investments_share
                state["allocation"]["cash"] += cash_share
                state["allocation"]["deposits"] += deposits_share

                for saving, amount, split in deposit_splits:
                    share = split.get(owner_id, ZERO)
                    if share == ZERO and amount != ZERO:
                        continue
                    state["deposits_list"].append(HolderDeposit(
                        saving_id=saving.id,
                        description=saving.description,
                        account_id=account.id,
                        account_name=account.name,
                        amount=share,
                        amount_total=amount,
                        date=saving.date,
                        maturity_date=saving.maturity_date,
                        status=saving.status or "active",
                        annual_interest_rate=Decimal(str(saving.annual_interest_rate or ZERO)),
                        share_pct=share_pct,
                        owners=owner_names,
                    ))

                for (
                    position, value, buckets, value_split,
                    invested_total, invested_split, bucket_splits,
                ) in investment_splits:
                    share_value = value_split.get(owner_id, ZERO)
                    share_invested = invested_split.get(owner_id, ZERO)
                    share_gain = share_value - share_invested
                    for bucket in INVESTMENT_BUCKETS:
                        state["allocation"][bucket] += bucket_splits.get(bucket, {}).get(owner_id, ZERO)
                    state["invested"] += share_invested
                    state["gain"] += share_gain
                    if share_value == ZERO and share_invested == ZERO:
                        continue
                    positive_buckets = [bucket for bucket, amount in buckets.items() if amount > ZERO]
                    bucket = positive_buckets[0] if len(positive_buckets) == 1 else "mixed"
                    state["holdings"].append(HolderInvestment(
                        investment_id=position.investment_id,
                        name=position.name,
                        account_id=account.id,
                        account_name=account.name,
                        category_name=position.category_name,
                        asset_class=position.asset_class,
                        bucket=bucket,
                        value=share_value,
                        value_total=value,
                        invested=share_invested,
                        invested_total=invested_total,
                        gain=share_gain,
                        share_pct=share_pct,
                        owners=owner_names,
                    ))

                state["accounts"].append(HolderAccountAnalysis(
                    account_id=account.id,
                    account_name=account.name,
                    currency=currency,
                    owners=owner_label,
                    owner_ids=owner_ids,
                    owner_names=owner_names,
                    share_pct=share_pct,
                    is_shared=len(owner_ids) > 1,
                    cash_total=cash,
                    cash=cash_share,
                    deposits_total=account_deposits,
                    deposits=deposits_share,
                    investments_total=account_investments,
                    investments=investments_share,
                    account_total=account_total,
                    total=cash_share + deposits_share + investments_share,
                    reconciled=bool(account.balance_reconciled),
                    wealth_type=wealth_type,
                ))

        holders = []
        for state in sorted(holder_state.values(), key=lambda item: item["user_id"]):
            allocation = AllocationBreakdown(**{
                bucket: allocation_value
                for bucket, allocation_value in state["allocation"].items()
            })
            total = state["cash"] + state["deposits"] + state["investments"]
            holders.append(HolderAnalysis(
                user_id=state["user_id"],
                key=state["key"],
                name=state["name"],
                first_name=state["first_name"],
                account_count=state["account_count"],
                shared_account_count=state["shared_account_count"],
                cash=state["cash"],
                deposits=state["deposits"],
                investments=state["investments"],
                total=total,
                invested=state["invested"],
                gain=state["gain"],
                allocation=allocation,
                accounts=sorted(state["accounts"], key=lambda item: item.account_name.lower()),
                holdings=sorted(state["holdings"], key=lambda item: (-item.value, item.name.lower())),
                deposits_list=sorted(
                    state["deposits_list"],
                    key=lambda item: (item.maturity_date is None, item.maturity_date or item.date or datetime.min.date()),
                ),
                unreconciled_accounts=state["unreconciled_accounts"],
                unvalued_positions=state["unvalued_positions"],
            ))

        if user_id is not None:
            holders = [holder for holder in holders if holder.user_id == user_id]

        totals = WealthTotals(
            cash=global_totals["cash"],
            deposits=global_totals["deposits"],
            investments=global_totals["investments"],
            known_capital=(
                global_totals["cash"]
                + global_totals["deposits"]
                + global_totals["investments"]
            ),
            investment_items=global_totals["investment_items"],
            unreconciled_accounts=global_totals["unreconciled_accounts"],
            unvalued_positions=global_totals["unvalued_positions"],
        )
        return WealthAnalysisResponse(
            generated_at=datetime.now(UTC).replace(tzinfo=None),
            totals=totals,
            allocation=AllocationBreakdown(**global_allocation),
            holders=holders,
        )

    def _classify_position(self, position) -> str:
        name = " ".join(part for part in (position.instrument_name, position.name) if part)
        return _classify_investment(name, position.category_name, position.asset_class)

    def _bucket_weights(
        self,
        position,
        children_by_parent: Mapping[int, list],
    ) -> dict[str, Decimal]:
        """Allocation weights for a position: grouped children, composition, or itself."""
        valued_children = [
            child for child in children_by_parent.get(position.investment_id, [])
            if child.position_status == "ACTIVE"
            and _currency(child.currency) == "EUR"
            and child.value is not None
            and Decimal(str(child.value)) > ZERO
        ]
        if valued_children:
            weights: dict[str, Decimal] = defaultdict(lambda: ZERO)
            for child in valued_children:
                weights[self._classify_position(child)] += Decimal(str(child.value))
            return dict(weights)

        if getattr(position, "has_composition", False) and position.composition:
            weights = defaultdict(lambda: ZERO)
            for part in position.composition:
                part_value = (
                    part.estimated_market_value
                    if part.estimated_market_value is not None
                    else part.estimated_value
                )
                if part_value is None:
                    part_value = getattr(part, "weight", None)
                if part_value is None or Decimal(str(part_value)) <= ZERO:
                    continue
                bucket = _classify_investment(part.name, None, part.asset_class)
                weights[bucket] += Decimal(str(part_value))
            if weights:
                return dict(weights)

        return {self._classify_position(position): ONE}
