from datetime import date as Date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, computed_field

FundQuantity = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=8)]
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
ISIN = Annotated[str, Field(pattern=r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")]


class FundOpening(BaseModel):
    isin: ISIN
    quantity: FundQuantity
    nav: FundQuantity
    reported_cost: Money | None = None


class PortfolioOpeningCreate(BaseModel):
    date: Date
    nav_date: Date
    cash: Money | None = None
    funds: list[FundOpening] = Field(min_length=1)


class PortfolioOpeningCash(BaseModel):
    cash: Money


class FundTradeCreate(BaseModel):
    date: Date
    isin: ISIN
    action: Literal["buy", "sell"]
    quantity: FundQuantity
    price_per_unit: FundQuantity
    fees: Decimal = Field(Decimal(0), ge=0, max_digits=18, decimal_places=10)
    amount: Money | None = None


class FundTradeOut(FundTradeCreate):
    id: int

    @computed_field
    @property
    def exact(self) -> dict[str, str | None]:
        return {
            "quantity": format(self.quantity, "f"),
            "price_per_unit": format(self.price_per_unit, "f"),
            "fees": format(self.fees, "f"),
            "amount": format(self.amount, "f") if self.amount is not None else None,
        }


class TrackedFund(BaseModel):
    instrument_id: int
    isin: str
    name: str
    opening_quantity: Decimal
    opening_nav: Decimal | None
    opening_value: Decimal
    reported_cost: Decimal | None
    quantity: Decimal
    average_price: Decimal | None
    purchase_average: Decimal | None
    comparable_average: Decimal | None
    comparable_gain: Decimal | None
    comparable_gain_pct: Decimal | None = None
    nav: Decimal | None
    nav_date: Date | None
    value: Decimal | None
    weight_pct: Decimal | None = None
    gain: Decimal | None
    realized_gain: Decimal
    trades: list[FundTradeOut]


class ManagedPortfolioOut(BaseModel):
    date: Date
    opening_nav_date: Date
    opening_funds_value: Decimal
    opening_cash: Decimal | None
    cash_change: Decimal
    cash: Decimal | None
    contributions: Decimal
    withdrawals: Decimal
    valuation_date: Date | None
    funds_value: Decimal | None
    value: Decimal | None
    gain: Decimal | None
    realized_gain: Decimal
    funds: list[TrackedFund]
