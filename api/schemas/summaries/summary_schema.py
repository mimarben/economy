from typing import List
from datetime import date as DateType, datetime
from decimal import Decimal
from pydantic import BaseModel, Field


class TotalByCategory(BaseModel):
    """Total amount aggregated by category."""
    category_id: int = Field(...)
    category_name: str = Field(...)
    type: str = Field(...)  # 'expense' | 'income' | 'investment'
    total: float = Field(...)


class TotalBySource(BaseModel):
    """Total amount aggregated by source."""
    source_id: int = Field(...)
    source_name: str = Field(...)
    type: str = Field(...)  # 'expense' | 'income'
    total: float = Field(...)


class TotalByUser(BaseModel):
    """Total expense amount aggregated by user."""
    user_id: int = Field(...)
    user_name: str = Field(...)
    total: float = Field(...)


class TotalOverTime(BaseModel):
    """Total amount aggregated by date."""
    date: DateType = Field(...)
    expense: float = Field(default=0.0)
    income: float = Field(default=0.0)
    investment: float = Field(default=0.0)
    net: float = Field(default=0.0)  # income - expense


class IncomeVsExpense(BaseModel):
    """Income vs Expense comparison."""
    total_income: float = Field(...)
    total_expense: float = Field(...)
    net: float = Field(...)
    count_transactions: int = Field(...)

class SummaryResponse(BaseModel):
    """Complete summary response with aggregated data."""
    period_start: DateType = Field(...)
    period_end: DateType = Field(...)
    totals_by_category: List[TotalByCategory] = Field(...)
    totals_by_source: List[TotalBySource] = Field(default_factory=list)
    totals_by_user: List[TotalByUser] = Field(default_factory=list)
    totals_over_time: List[TotalOverTime] = Field(...)
    income_vs_expense: IncomeVsExpense = Field(...)

    class Config:
        from_attributes = True


class WealthAccount(BaseModel):
    account_id: int
    account_name: str
    currency: str
    owners: str
    owner_ids: list[int] = Field(default_factory=list)
    owner_names: list[str] = Field(default_factory=list)
    cash: Decimal | None
    cash_reconciled: bool
    deposits: Decimal
    investments: Decimal
    known_capital: Decimal
    investment_items: int
    unvalued_positions: int
    wealth_type: str = "bank"


class WealthOwner(BaseModel):
    owner_key: str
    owner_name: str
    account_count: int
    cash: Decimal
    deposits: Decimal
    investments: Decimal
    known_capital: Decimal
    investment_items: int
    unreconciled_accounts: int
    unvalued_positions: int


class WealthTotals(BaseModel):
    cash: Decimal
    deposits: Decimal
    investments: Decimal
    known_capital: Decimal
    investment_items: int
    unreconciled_accounts: int
    unvalued_positions: int


class WealthSummaryResponse(BaseModel):
    generated_at: datetime
    currency: str = "EUR"
    totals: WealthTotals
    owners: list[WealthOwner]
    accounts: list[WealthAccount]


class AllocationBreakdown(BaseModel):
    """Where the money sits: investments by asset type plus cash and deposits."""
    equity: Decimal = Decimal("0")
    fixed_income: Decimal = Decimal("0")
    mixed: Decimal = Decimal("0")
    other: Decimal = Decimal("0")
    cash: Decimal = Decimal("0")
    deposits: Decimal = Decimal("0")


class HolderAccountAnalysis(BaseModel):
    account_id: int
    account_name: str
    currency: str
    owners: str
    owner_ids: list[int] = Field(default_factory=list)
    owner_names: list[str] = Field(default_factory=list)
    share_pct: Decimal
    is_shared: bool
    cash_total: Decimal
    cash: Decimal
    deposits_total: Decimal
    deposits: Decimal
    investments_total: Decimal
    investments: Decimal
    account_total: Decimal
    total: Decimal
    reconciled: bool
    wealth_type: str = "bank"


class HolderInvestment(BaseModel):
    investment_id: int
    name: str
    account_id: int
    account_name: str
    category_name: str | None = None
    asset_class: str | None = None
    bucket: str
    value: Decimal
    value_total: Decimal
    invested: Decimal
    invested_total: Decimal
    gain: Decimal
    share_pct: Decimal
    owners: list[str] = Field(default_factory=list)


class HolderDeposit(BaseModel):
    saving_id: int
    description: str
    account_id: int
    account_name: str
    amount: Decimal
    amount_total: Decimal
    date: DateType | None = None
    maturity_date: DateType | None = None
    status: str = "active"
    annual_interest_rate: Decimal = Decimal("0")
    share_pct: Decimal
    owners: list[str] = Field(default_factory=list)


class HolderAnalysis(BaseModel):
    user_id: int
    key: str
    name: str
    first_name: str
    account_count: int
    shared_account_count: int
    cash: Decimal
    deposits: Decimal
    investments: Decimal
    total: Decimal
    invested: Decimal
    gain: Decimal
    allocation: AllocationBreakdown
    accounts: list[HolderAccountAnalysis] = Field(default_factory=list)
    holdings: list[HolderInvestment] = Field(default_factory=list)
    deposits_list: list[HolderDeposit] = Field(default_factory=list)
    unreconciled_accounts: int = 0
    unvalued_positions: int = 0


class WealthAnalysisResponse(BaseModel):
    generated_at: datetime
    currency: str = "EUR"
    totals: WealthTotals
    allocation: AllocationBreakdown
    holders: list[HolderAnalysis]
