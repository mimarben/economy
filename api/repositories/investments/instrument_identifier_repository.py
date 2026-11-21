"""Repository for InstrumentIdentifier entity."""
from typing import List, Optional

from sqlalchemy import select

from models import InstrumentIdentifier
from repositories.core.base_repository import BaseRepository


class InstrumentIdentifierRepository(BaseRepository[InstrumentIdentifier]):
    """Repository for InstrumentIdentifier with custom queries."""

    def __init__(self, db):
        super().__init__(db, InstrumentIdentifier)

    def get_by_instrument(self, instrument_id: int) -> List[InstrumentIdentifier]:
        """Get all identifiers for an instrument."""
        stmt = self._base_query().where(
            InstrumentIdentifier.instrument_id == instrument_id
        )
        return self.db.execute(stmt).scalars().all()

    def find_existing(
        self,
        identifier_type: str,
        value: str,
        provider=None,
        exchange=None,
        exclude_id: int | None = None,
    ) -> Optional[InstrumentIdentifier]:
        """Find an identifier equal to the given one (duplicate guard)."""
        stmt = (
            self._base_query()
            .where(
                InstrumentIdentifier.identifier_type == identifier_type,
                InstrumentIdentifier.value == value,
            )
        )
        if str(identifier_type).upper() != "ISIN":
            stmt = stmt.where(
                InstrumentIdentifier.provider == provider
                if provider is not None
                else InstrumentIdentifier.provider.is_(None)
            )
            stmt = stmt.where(
                InstrumentIdentifier.exchange == exchange
                if exchange is not None
                else InstrumentIdentifier.exchange.is_(None)
            )
        if exclude_id is not None:
            stmt = stmt.where(InstrumentIdentifier.id != exclude_id)
        return self.db.execute(stmt).scalars().one_or_none()
