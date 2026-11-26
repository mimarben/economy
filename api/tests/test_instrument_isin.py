"""Instrument ISIN: the ISIN lives on the instrument row.

Replaces the former instrument_identifiers CRUD tests (that table was folded
into ``instruments.isin``). All tests run against the in-memory SQLite session
from conftest.
"""
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from models import Instrument
from schemas.investments.instrument_schema import InstrumentCreate, InstrumentUpdate
from services.investments.instrument_service import InstrumentService


ISIN_A = "IE00B83YJG36"
ISIN_B = "LU0996175948"


def _instrument_data(name: str, isin=None, asset_class="FUND") -> InstrumentCreate:
    return InstrumentCreate(
        name=name,
        asset_class=asset_class,
        category_id=1,
        currency="EUR",
        isin=isin,
    )


def _stored(db_session, instrument_id: int) -> Instrument:
    return db_session.execute(
        select(Instrument).where(Instrument.id == instrument_id)
    ).scalars().one()


class TestInstrumentIsin:
    def test_create_normalizes_isin(self, db_session):
        """The ISIN is stored trimmed, without inner spaces and upper-case."""
        created = InstrumentService(db_session).create(
            _instrument_data("iShares Developed Real Estate", isin=" ie00b83yjg36 ")
        )

        stored = _stored(db_session, created.id)
        assert stored.isin == ISIN_A
        assert created.isin == ISIN_A

    def test_create_without_isin(self, db_session):
        """Managed portfolios and pending components may have no ISIN."""
        service = InstrumentService(db_session)
        service.create(_instrument_data("Cartera Gestionada MyInvestor", asset_class="MANAGED_PORTFOLIO"))
        service.create(_instrument_data("Otra cartera sin ISIN", asset_class="MANAGED_PORTFOLIO"))

        assert len(db_session.execute(select(Instrument)).scalars().all()) == 2

    def test_search_and_get_by_isin(self, db_session):
        service = InstrumentService(db_session)
        instrument = service.create(_instrument_data("Test Instrument", isin=ISIN_A))

        assert [row.id for row in service.search_by_isin("ie00b83yjg36")] == [instrument.id]
        assert service.repository.get_by_isin(ISIN_A).id == instrument.id
        assert service.repository.get_by_isins([ISIN_A, "ES0116396005"]).keys() == {ISIN_A}
        assert service.repository.get_isins_by_instrument_ids([instrument.id]) == {instrument.id: ISIN_A}

    def test_duplicated_isin_is_rejected(self, db_session):
        """The same asset must not be registered twice."""
        service = InstrumentService(db_session)
        service.create(_instrument_data("iShares Developed Real Estate", isin=ISIN_A))

        with pytest.raises(ValueError, match="DUPLICATED_ISIN"):
            service.create(_instrument_data("iShares Real Estate (copia)", isin=ISIN_A))

        assert len(db_session.execute(select(Instrument)).scalars().all()) == 1

    def test_update_to_a_taken_isin_is_rejected(self, db_session):
        service = InstrumentService(db_session)
        service.create(_instrument_data("Fondo A", isin=ISIN_A))
        second = service.create(_instrument_data("Fondo B", isin=ISIN_B))

        with pytest.raises(ValueError, match="DUPLICATED_ISIN"):
            service.update(second.id, InstrumentUpdate(isin=ISIN_A))

        assert _stored(db_session, second.id).isin == ISIN_B

    def test_update_keeps_or_changes_its_own_isin(self, db_session):
        service = InstrumentService(db_session)
        instrument = service.create(_instrument_data("Fondo A", isin=ISIN_A))

        # Re-sending the same ISIN is not a collision with itself
        assert service.update(instrument.id, InstrumentUpdate(isin=ISIN_A)).isin == ISIN_A
        updated = service.update(instrument.id, InstrumentUpdate(isin="lu0389811539"))
        assert updated.isin == "LU0389811539"

    def test_find_or_create_resolves_by_isin(self, db_session):
        service = InstrumentService(db_session)
        created = service.create(_instrument_data("Fondo A", isin=ISIN_A))

        found = service.find_or_create(_instrument_data("Fondo A (otro nombre)", isin=ISIN_A))
        assert found.id == created.id
        assert len(db_session.execute(select(Instrument)).scalars().all()) == 1

    def test_invalid_isin_is_rejected(self, db_session):
        with pytest.raises(ValidationError):
            _instrument_data("Fondo A", isin="NOT-AN-ISIN")
