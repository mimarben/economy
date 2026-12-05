"""Service for IncomesCategory implementing CRUD operations."""
from sqlalchemy.orm import Session
from sqlalchemy import select
from repositories.incomes.income_category_repository import IncomesCategoryRepository
from schemas.incomes.income_category_schema import IncomeCategoryCreate, IncomeCategoryRead, IncomeCategoryUpdate
from models import IncomesCategory, Income, CategoryRule, TransactionEnum
from services.core.base_service import BaseService


class IncomesCategoryService(BaseService[IncomesCategory, IncomeCategoryRead, IncomeCategoryCreate, IncomeCategoryUpdate]):
    """Service for IncomesCategory domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=IncomesCategory,
            repository=IncomesCategoryRepository(db),
            read_schema=IncomeCategoryRead
        )

    def delete(self, id: int, reassign_to_id: int | None = None) -> bool:
        source = self.repository.get_by_id(id)
        if not source:
            return False

        incomes = self.db.execute(
            select(Income).where(Income.deleted_at.is_(None), Income.category_id == id)
        ).scalars().all()
        rules = self.db.execute(
            select(CategoryRule).where(
                CategoryRule.deleted_at.is_(None),
                CategoryRule.type == TransactionEnum.INCOME,
                CategoryRule.category_id == id,
            )
        ).scalars().all()

        if incomes or rules:
            if reassign_to_id is None:
                raise ValueError("A replacement category is required")
            target = self.repository.get_by_id(reassign_to_id)
            if not target:
                raise ValueError("The replacement category does not exist")
            if reassign_to_id == id:
                raise ValueError("A category cannot replace itself")

            for income in incomes:
                income.category_id = reassign_to_id
            for rule in rules:
                rule.category_id = reassign_to_id

        return super().delete(id)
