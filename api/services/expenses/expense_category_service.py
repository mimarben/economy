"""Service for ExpensesCategory implementing CRUD operations."""
from sqlalchemy.orm import Session
from sqlalchemy import select
from repositories.expenses.expense_category_repository import ExpensesCategoryRepository
from schemas.expenses.expense_category_schema import ExpenseCategoryCreate, ExpenseCategoryRead, ExpenseCategoryUpdate
from models import ExpensesCategory, Expense, CategoryRule, TransactionEnum
from services.core.base_service import BaseService


class ExpensesCategoryService(BaseService[ExpensesCategory, ExpenseCategoryRead, ExpenseCategoryCreate, ExpenseCategoryUpdate]):
    """Service for ExpensesCategory domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=ExpensesCategory,
            repository=ExpensesCategoryRepository(db),
            read_schema=ExpenseCategoryRead
        )

    def delete(self, id: int, reassign_to_id: int | None = None) -> bool:
        source = self.repository.get_by_id(id)
        if not source:
            return False

        expenses = self.db.execute(
            select(Expense).where(Expense.deleted_at.is_(None), Expense.category_id == id)
        ).scalars().all()
        rules = self.db.execute(
            select(CategoryRule).where(
                CategoryRule.deleted_at.is_(None),
                CategoryRule.type == TransactionEnum.EXPENSE,
                CategoryRule.category_id == id,
            )
        ).scalars().all()

        if expenses or rules:
            if reassign_to_id is None:
                raise ValueError("A replacement category is required")
            target = self.repository.get_by_id(reassign_to_id)
            if not target:
                raise ValueError("The replacement category does not exist")
            if reassign_to_id == id:
                raise ValueError("A category cannot replace itself")

            for expense in expenses:
                expense.category_id = reassign_to_id
            for rule in rules:
                rule.category_id = reassign_to_id

        return super().delete(id)
