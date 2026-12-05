"""Service for InvestmentsCategory implementing CRUD operations."""
from sqlalchemy.orm import Session
from sqlalchemy import select
from repositories.investments.investment_category_repository import InvestmentsCategoryRepository
from schemas.investments.investment_category_schema import InvestmentCategoryCreate, InvestmentCategoryRead, InvestmentCategoryUpdate
from models import InvestmentsCategory, Investment, Instrument, CategoryRule, TransactionEnum
from services.core.base_service import BaseService


class InvestmentsCategoryService(BaseService[InvestmentsCategory, InvestmentCategoryRead, InvestmentCategoryCreate, InvestmentCategoryUpdate]):
    """Service for InvestmentsCategory domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=InvestmentsCategory,
            repository=InvestmentsCategoryRepository(db),
            read_schema=InvestmentCategoryRead
        )

    def delete(self, id: int, reassign_to_id: int | None = None) -> bool:
        source = self.repository.get_by_id(id)
        if not source:
            return False

        investments = self.db.execute(
            select(Investment).where(Investment.deleted_at.is_(None), Investment.category_id == id)
        ).scalars().all()
        instruments = self.db.execute(
            select(Instrument).where(Instrument.deleted_at.is_(None), Instrument.category_id == id)
        ).scalars().all()
        rules = self.db.execute(
            select(CategoryRule).where(
                CategoryRule.deleted_at.is_(None),
                CategoryRule.type == TransactionEnum.INVESTMENT,
                CategoryRule.category_id == id,
            )
        ).scalars().all()

        if investments or instruments or rules:
            if reassign_to_id is None:
                raise ValueError("A replacement category is required")
            target = self.repository.get_by_id(reassign_to_id)
            if not target:
                raise ValueError("The replacement category does not exist")
            if reassign_to_id == id:
                raise ValueError("A category cannot replace itself")

            for investment in investments:
                investment.category_id = reassign_to_id
            for instrument in instruments:
                instrument.category_id = reassign_to_id
            for rule in rules:
                rule.category_id = reassign_to_id

        return super().delete(id)
