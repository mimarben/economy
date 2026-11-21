"""InstrumentIdentifier CRUD: service + router meta (managed from the UI).

All tests run against the in-memory SQLite session from conftest.
"""
from models import Instrument, InstrumentIdentifier
from schemas.investments.instrument_identifier_schema import InstrumentIdentifierCreate
from services.investments.instrument_identifier_service import InstrumentIdentifierService


def _instrument(db_session, name: str = "MyInvestor Cartera Red") -> Instrument:
    instrument = Instrument(
        name=name,
        asset_class="MANAGED_PORTFOLIO",
        category_id=1,
        currency="EUR",
    )
    db_session.add(instrument)
    db_session.commit()
    return instrument


class TestInstrumentIdentifierService:
    def test_create_and_get_by_instrument(self, db_session):
        instrument = _instrument(db_session)
        service = InstrumentIdentifierService(db_session)

        created = service.create(InstrumentIdentifierCreate(
            instrument_id=instrument.id,
            identifier_type="ISIN",
            value="IE00B83YJG36",
            is_primary=True,
        ))

        assert created.id is not None
        rows = service.get_by_instrument(instrument.id)
        assert len(rows) == 1
        assert rows[0].value == "IE00B83YJG36"
        assert rows[0].identifier_type == "ISIN"

    def test_filter_returns_only_that_instrument(self, db_session):
        first = _instrument(db_session, "Cartera Red")
        second = _instrument(db_session, "Vanguard US 500")
        service = InstrumentIdentifierService(db_session)
        service.create(InstrumentIdentifierCreate(
            instrument_id=first.id, identifier_type="ISIN", value="IE00B83YJG36",
        ))
        service.create(InstrumentIdentifierCreate(
            instrument_id=second.id, identifier_type="ISIN", value="IE0032126645",
        ))

        assert [r.value for r in service.get_by_instrument(first.id)] == ["IE00B83YJG36"]

    def test_delete_is_soft(self, db_session):
        instrument = _instrument(db_session)
        service = InstrumentIdentifierService(db_session)
        created = service.create(InstrumentIdentifierCreate(
            instrument_id=instrument.id, identifier_type="TICKER", value="0P0000Y354.F",
        ))

        assert service.delete(created.id) is True
        assert service.get_by_instrument(instrument.id) == []
        # Soft delete: the row is still in the table
        from sqlalchemy import select
        remaining = db_session.execute(
            select(InstrumentIdentifier).where(InstrumentIdentifier.id == created.id)
        ).scalars().one()
        assert remaining.deleted_at is not None
