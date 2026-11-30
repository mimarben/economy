"""Position schema: what a position carries (and what it no longer does).

A position (``investments``) names a product through ``instrument_id``; it
carries neither money (``amount``) nor an ISIN of its own. Those come from
the movements and from the instrument. The /meta contract matters because
the Angular form is generated from it.
"""
from datetime import date

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from models import Investment
from position_helpers import make_instrument
from schemas.investments.investment_schema import InvestmentBase, InvestmentCreate, InvestmentUpdate
from schemas.core.export_schema import export_schema
from services.investments.investment_service import InvestmentService


def _payload(**overrides) -> dict:
    payload = {
        "description": "TR: Oro",
        "date": date(2026, 11, 28),
        "currency": "EUR",
        "account_id": 1,
        "category_id": 1,
    }
    payload.update(overrides)
    return payload


class TestPositionSchema:
    def test_date_defaults_to_today(self):
        assert InvestmentCreate(**_payload()).date == date.today()

    def test_amount_and_isin_are_not_part_of_a_position(self):
        """They are not fields: extra keys are ignored by pydantic and never stored."""
        position = InvestmentCreate(**_payload(amount="1000.00", isin="IE00B579F325"))
        assert not hasattr(position, "amount")
        assert not hasattr(position, "isin")

    def test_instrument_link_is_optional(self):
        assert InvestmentCreate(**_payload()).instrument_id is None
        assert InvestmentCreate(**_payload(instrument_id=7)).instrument_id == 7

    def test_update_accepts_and_clears_the_instrument(self):
        assert InvestmentUpdate(**{"instrument_id": 7}).instrument_id == 7
        update = InvestmentUpdate.model_validate({"instrument_id": None})
        assert update.model_dump(exclude_unset=True) == {"instrument_id": None}

    def test_unknown_instrument_is_rejected(self, db_session):
        with pytest.raises(ValueError, match="INSTRUMENT_NOT_FOUND"):
            InvestmentService(db_session).create(InvestmentCreate(**_payload(instrument_id=999)))


class TestPositionPersistence:
    def test_create_links_the_instrument(self, db_session):
        instrument = make_instrument(db_session, "Invesco Physical Gold ETC", "IE00B579F325", asset_class="ETF")

        result = InvestmentService(db_session).create(
            InvestmentCreate(**_payload(instrument_id=instrument.id))
        )

        stored = db_session.execute(
            select(Investment).where(Investment.id == result.id)
        ).scalars().one()
        assert stored.instrument_id == instrument.id
        assert stored.dedup_hash

    def test_same_position_twice_is_a_duplicate(self, db_session):
        """The friendly DUPLICATE_TRANSACTION error relies on Postgres naming
        the constraint, which SQLite does not, so the IntegrityError itself
        is asserted here. A different day is a different position."""
        service = InvestmentService(db_session)
        first = service.create(InvestmentCreate(**_payload()))

        with pytest.raises(IntegrityError):
            service.create(InvestmentCreate(**_payload()))

        second = service.create(InvestmentCreate(**_payload(date=date(2026, 11, 29))))
        assert second.id != first.id


class TestMetaContract:
    def test_meta_lists_the_position_fields_only(self):
        """The Angular form is metadata-driven: money must not be asked here."""
        keys = {field["key"] for field in export_schema(InvestmentBase)["fields"]}
        assert "instrument_id" in keys
        assert "amount" not in keys
        assert "isin" not in keys
