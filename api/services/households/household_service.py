"""Service for Household implementing CRUD operations."""
from typing import Optional, List
from sqlalchemy import select
from sqlalchemy.orm import Session
from repositories.households.household_repository import HouseholdRepository
from schemas.households.household_schema import HouseholdCreate, HouseholdRead, HouseholdUpdate
from models import Household, HouseholdMember
from services.core.base_service import BaseService


class HouseholdService(BaseService[Household, HouseholdRead, HouseholdCreate, HouseholdUpdate]):
    """Service for Household domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=Household,
            repository=HouseholdRepository(db),
            read_schema=HouseholdRead
        )

    # ======================
    # USER-SCOPED HELPERS
    # ======================

    def _user_household_ids(self, user_id: int) -> set[int]:
        """Return the set of household IDs the user belongs to."""
        stmt = select(HouseholdMember.household_id).where(
            HouseholdMember.user_id == user_id
        )
        rows = self.db.execute(stmt).scalars().all()
        return set(rows)

    def get_by_id_for_user(self, id: int, user_id: int) -> Optional[HouseholdRead]:
        """Get a household only if the user is a member of it."""
        household_ids = self._user_household_ids(user_id)
        if id not in household_ids:
            return None
        return self.get_by_id(id)

    def get_all_for_user(self, user_id: int) -> List[HouseholdRead]:
        """List all households where the user is a member."""
        household_ids = self._user_household_ids(user_id)
        if not household_ids:
            return []
        objs = self.repository.search(id__in=list(household_ids))
        objs.sort(key=lambda obj: obj.id, reverse=True)
        return [self.read_schema.model_validate(o) for o in objs]

    def delete_for_user(self, id: int, user_id: int) -> bool:
        """Delete a household only if the user is a member of it."""
        household_ids = self._user_household_ids(user_id)
        if id not in household_ids:
            return False
        return self.delete(id)
