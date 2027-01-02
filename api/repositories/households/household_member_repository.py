"""Repository for HouseholdMember entity following segregated interfaces."""
from typing import List
from repositories.core.base_repository import BaseRepository
from models import HouseholdMember


class HouseholdMemberRepository(BaseRepository[HouseholdMember]):
    """Repository for HouseholdMember with custom queries."""

    def __init__(self, db):
        super().__init__(db, HouseholdMember)

    def search(self, **filters) -> List[HouseholdMember]:
        # Support household_id_in filter
        household_ids = filters.pop('household_id_in', None)
        objs = super().search(**filters)
        if household_ids is not None:
            objs = [obj for obj in objs if obj.household_id in household_ids]
        return objs
