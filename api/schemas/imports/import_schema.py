from typing import List, Literal, Optional
from pydantic import AliasChoices, BaseModel, Field




class ExpenseImportCreate(BaseModel):
    """Schema for expense import - category_id is optional (will be auto-categorized)."""
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=500)
    amount: float  # Can be negative for transfers
    date: str  # Import accepts string, parsed as datetime
    currency: str
    user_id: int = Field(..., gt=0)
    source_id: Optional[int] = Field(None, gt=0)
    category_id: Optional[int] = None  # Optional - will be auto-categorized
    account_id: Optional[int] = Field(None, gt=0)
    card_id: Optional[int] = Field(None, gt=0)
    ignore_in_analysis: Optional[bool] = False
    transaction_type: Optional[Literal["expense", "income", "transfer"]] = None
    transfer_counterparty_account_id: Optional[int] = Field(
        None,
        gt=0,
        validation_alias=AliasChoices("transfer_counterparty_account_id", "transfer_account_id"),
    )


class IncomeImportCreate(BaseModel):
    """Schema for income import - category_id is optional (will be auto-categorized)."""
    # Income model has no `name` column; kept for backwards compatibility.
    name: Optional[str] = Field(None, max_length=255)
    description: Optional[str] = Field(None, max_length=500)
    amount: float  # Can be negative for transfers
    date: str  # Import accepts string, parsed as datetime
    currency: str
    source_id: Optional[int] = Field(None, gt=0)
    category_id: Optional[int] = None  # Optional - will be auto-categorized
    account_id: Optional[int] = Field(None, gt=0)
    ignore_in_analysis: Optional[bool] = False
    transaction_type: Optional[Literal["expense", "income", "transfer"]] = None
    transfer_counterparty_account_id: Optional[int] = Field(
        None,
        gt=0,
        validation_alias=AliasChoices("transfer_counterparty_account_id", "transfer_account_id"),
    )
    # When present, this income-shaped import row is stored as an investment
    # interest movement instead of a second income transaction.
    investment_id: Optional[int] = Field(None, gt=0)


class BulkImportRequest(BaseModel):
    """Schema for bulk import of incomes and expenses atomically."""
    expenses: List[ExpenseImportCreate] = Field(default_factory=list, max_length=500)
    incomes: List[IncomeImportCreate] = Field(default_factory=list, max_length=500)
    # Option: auto_categorize transactions if category_id is null
    auto_categorize: bool = Field(default=True)
