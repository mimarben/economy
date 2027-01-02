"""Service for HouseholdMember implementing CRUD operations."""
from typing import Optional, List
from sqlalchemy import select
from sqlalchemy.orm import Session
from repositories.households.household_member_repository import HouseholdMemberRepository
from schemas.households.household_member_schema import HouseholdMemberCreate, HouseholdMemberRead, HouseholdMemberUpdate
from models import HouseholdMember
from services.core.base_service import BaseService


class HouseholdMemberService(BaseService[HouseholdMember, HouseholdMemberRead, HouseholdMemberCreate, HouseholdMemberUpdate]):
    """Service for HouseholdMember domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=HouseholdMember,
            repository=HouseholdMemberRepository(db),
            read_schema=HouseholdMemberRead
        )

    # ======================
    # USER-SCOPED HELPERS
    # ======================

    def _user_member_ids(self, user_id: int) -> set[int]:
        """Return all member IDs in households where the user is a member."""
        household_ids = select(HouseholdMember.household_id).where(
            HouseholdMember.user_id == user_id
        ).scalar_subquery()
        stmt = select(HouseholdMember.id).where(
            HouseholdMember.household_id.in_(household_ids)
        )
        rows = self.db.execute(stmt).scalars().all()
        return set(rows)

    def get_by_id_for_user(self, id: int, user_id: int) -> Optional[HouseholdMemberRead]:
        """Get a household member record only if it belongs to the user."""
        member_ids = self._user_member_ids(user_id)
        if id not in member_ids:
            return None
        return self.get_by_id(id)

    def get_all_for_user(self, user_id: int) -> List[HouseholdMemberRead]:
        """List all members of households where the user is a member."""
        household_ids = self.db.execute(
            select(HouseholdMember.household_id).where(
                HouseholdMember.user_id == user_id
            )
        ).scalars().all()
        if not household_ids:
            return []
        objs = self.repository.search(household_id__in=household_ids)
        objs.sort(key=lambda obj: obj.id, reverse=True)
        return [self.read_schema.model_validate(o) for o in objs]

    def update_for_user(self, id: int, data, user_id: int) -> Optional[HouseholdMemberRead]:
        """Update a household member record only if it belongs to the user."""
        member_ids = self._user_member_ids(user_id)
        if id not in member_ids:
            return None
        return self.update(id, data)

    def delete_for_user(self, id: int, user_id: int) -> bool:
        """Delete a household member record only if it belongs to the user."""
        member_ids = self._user_member_ids(user_id)
        if id not in member_ids:
            return False
        return self.delete(id)
