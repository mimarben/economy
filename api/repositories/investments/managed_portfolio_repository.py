from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import AccountUser, Instrument, Investment, ManagedPortfolioFundEntry, ManagedPortfolioOpening


class ManagedPortfolioRepository:
    def __init__(self, db: Session):
        self.db = db

    def lock_investment(self, investment_id: int, user_id: int | None) -> Investment | None:
        stmt = select(Investment).where(Investment.id == investment_id, Investment.deleted_at.is_(None))
        if user_id is not None:
            stmt = stmt.where(select(AccountUser.account_id).where(
                AccountUser.account_id == Investment.account_id,
                AccountUser.user_id == user_id,
            ).exists())
        return self.db.scalar(stmt.with_for_update())

    def get_openings(self, ids: Sequence[int]) -> list[ManagedPortfolioOpening]:
        return list(self.db.scalars(select(ManagedPortfolioOpening).where(
            ManagedPortfolioOpening.investment_id.in_(ids), ManagedPortfolioOpening.deleted_at.is_(None),
        )))

    def get_entries(self, ids: Sequence[int]) -> list[tuple[ManagedPortfolioFundEntry, Instrument]]:
        return [(entry, instrument) for entry, instrument in self.db.execute(
            select(ManagedPortfolioFundEntry, Instrument)
            .join(Instrument, Instrument.id == ManagedPortfolioFundEntry.instrument_id)
            .where(ManagedPortfolioFundEntry.investment_id.in_(ids), ManagedPortfolioFundEntry.deleted_at.is_(None))
            .order_by(ManagedPortfolioFundEntry.date, ManagedPortfolioFundEntry.id)
        )]

    def add_opening(self, opening: ManagedPortfolioOpening, entries: Sequence[ManagedPortfolioFundEntry]) -> None:
        self.db.add(opening)
        self.db.flush()
        self.db.add_all(entries)

    def add_entry(self, entry: ManagedPortfolioFundEntry) -> int:
        self.db.add(entry)
        self.db.flush()
        return entry.id

    def uses_instrument(self, instrument_id: int) -> bool:
        return bool(self.db.scalar(select(select(ManagedPortfolioFundEntry.id).where(
            ManagedPortfolioFundEntry.instrument_id == instrument_id,
            ManagedPortfolioFundEntry.deleted_at.is_(None),
        ).exists())))
