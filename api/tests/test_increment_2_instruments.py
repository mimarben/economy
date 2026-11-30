"""Tests for Increment 2: Instruments, Compositions and Search.

Covers:
- InstrumentService/Repository CRUD and search (by ISIN, name)
- Attach existing investments to instruments
- InvestmentComposition CRUD (informational only, does not affect totals)
- ManagedPortfolio can be created without ISIN
- Ambiguous search results return all matches (no auto-selection)

ISIN behaviour itself (uniqueness, normalization) lives in test_instrument_isin.py.
"""
from datetime import date
from decimal import Decimal
import pytest
from sqlalchemy import select

from models import Investment, Instrument, InvestmentComposition
from position_helpers import make_instrument, make_position
from routers.investments.instrument_router import delete as delete_instrument
from schemas.investments.instrument_schema import InstrumentCreate, InstrumentUpdate
from schemas.investments.investment_composition_schema import CompositionUpsertRequest
from services.investments.instrument_service import InstrumentService
from services.investments.investment_composition_service import InvestmentCompositionService
from services.investments.investment_service import InvestmentService
from schemas.investments.investment_schema import InvestmentCreate as InvestmentCreateSchema


ISIN_A = "IE00B83YJG36"


class TestInstrumentCRUD:
    """Test Instrument CRUD operations."""

    def test_create_instrument_with_isin(self, db_session):
        """Create an instrument carrying its ISIN."""
        service = InstrumentService(db_session)

        instrument_data = InstrumentCreate(
            name="iShares Developed Real Estate",
            description="ETF that tracks real estate index",
            asset_class="ETF",
            category_id=1,
            currency="EUR",
            is_active=True,
            isin=ISIN_A,
        )
        instrument = service.create(instrument_data)

        # Verify
        stmt = select(Instrument).where(Instrument.id == instrument.id)
        stored = db_session.execute(stmt).scalars().one()
        assert stored.name == "iShares Developed Real Estate"
        assert stored.asset_class == "ETF"
        assert stored.isin == ISIN_A

    def test_create_managed_portfolio_without_isin(self, db_session):
        """ManagedPortfolio can be created without an ISIN."""
        service = InstrumentService(db_session)

        # Create a managed portfolio without ISIN
        instrument_data = InstrumentCreate(
            name="Cartera Gestionada MyInvestor",
            description="Cartera gestionada automáticamente",
            asset_class="MANAGED_PORTFOLIO",
            category_id=1,
            currency="EUR",
            is_active=True,
        )
        instrument = service.create(instrument_data)

        # Verify it was created without ISIN
        stmt = select(Instrument).where(Instrument.id == instrument.id)
        stored = db_session.execute(stmt).scalars().one()
        assert stored.asset_class == "MANAGED_PORTFOLIO"
        assert stored.isin is None

    def test_update_instrument(self, db_session):
        """Update an existing instrument."""
        service = InstrumentService(db_session)

        # Create instrument
        instrument_data = InstrumentCreate(
            name="Original Name",
            asset_class="ETF",
            category_id=1,
            currency="EUR",
        )
        instrument = service.create(instrument_data)

        # Update it
        update_data = InstrumentUpdate(
            name="Updated Name",
            description="Updated description",
        )
        updated = service.update(instrument.id, update_data)

        assert updated.name == "Updated Name"
        assert updated.description == "Updated description"

    def test_delete_unused_instrument_keeps_the_row_but_hides_it_from_the_catalog(self, db_session):
        service = InstrumentService(db_session)
        instrument = make_instrument(db_session, "Unused instrument")

        assert delete_instrument(instrument.id, db_session).status_code == 204
        assert service.get_by_id(instrument.id) is None
        assert db_session.get(Instrument, instrument.id).deleted_at is not None

    def test_delete_rejects_instruments_referenced_by_positions_or_compositions(self, db_session):
        held = make_instrument(db_session, "Held instrument")
        parent = make_instrument(db_session, "Managed portfolio", asset_class="MANAGED_PORTFOLIO")
        component = make_instrument(db_session, "Portfolio component")
        make_position(db_session, held)
        InvestmentCompositionService(db_session).upsert_composition(
            parent.id,
            CompositionUpsertRequest(
                items=[{"component_instrument_id": component.id, "weight": 100}],
                valid_from=date(2026, 11, 20),
            ),
        )

        for instrument in (held, parent, component):
            response = delete_instrument(instrument.id, db_session)
            assert response.status_code == 409
            assert b"INSTRUMENT_IN_USE" in response.body
            assert instrument.deleted_at is None


class TestInstrumentSearch:
    """Test instrument search by various criteria."""

    def test_search_by_isin(self, db_session):
        """Search instruments by ISIN."""
        service = InstrumentService(db_session)
        instrument_data = InstrumentCreate(
            name="Test Instrument",
            asset_class="ETF",
            category_id=1,
            currency="EUR",
            isin=ISIN_A,
        )
        instrument = service.create(instrument_data)

        # Search by ISIN
        results = service.search_by_isin(ISIN_A)
        assert len(results) == 1
        assert results[0].id == instrument.id

    def test_search_by_name(self, db_session):
        """Search instruments by name (partial match)."""
        service = InstrumentService(db_session)

        # Create instruments
        for name in ["Test Fund A", "Test Fund B", "Other Fund"]:
            instrument_data = InstrumentCreate(
                name=name,
                asset_class="FUND",
                category_id=1,
                currency="EUR",
            )
            service.create(instrument_data)

        # Search by partial name
        results = service.search_by_name("Test")
        assert len(results) == 2

    def test_ambiguous_search_returns_all(self, db_session):
        """Ambiguous search (e.g., 'Bitcoin') should return all matches, not auto-select."""
        service = InstrumentService(db_session)

        # Create multiple instruments with similar names
        for name in ["Bitcoin", "Bitcoin Fund", "Bitcoin ETF"]:
            instrument_data = InstrumentCreate(
                name=name,
                asset_class="CRYPTO",
                category_id=1,
                currency="USD",
            )
            service.create(instrument_data)

        # Search by partial name
        results = service.search_by_name("Bitcoin")
        assert len(results) == 3, "Should return all matches, not auto-select one"


class TestAttachInvestment:
    """Test attaching existing investments to instruments."""

    def test_attach_investment_to_instrument(self, db_session):
        """Attach an existing investment to an instrument."""
        # Create investment first
        investment_service = InvestmentService(db_session)

        # Create investment without instrument
        inv_data = InvestmentCreateSchema(
            description="Test Investment",
            date=date(2026, 11, 20),
            currency="EUR",
            account_id=1,
            category_id=1,
        )
        investment = investment_service.create(inv_data)
        assert investment.instrument_id is None

        # Create instrument
        instrument_service = InstrumentService(db_session)
        instrument_data = InstrumentCreate(
            name="Test Instrument",
            asset_class="ETF",
            category_id=1,
            currency="EUR",
        )
        instrument = instrument_service.create(instrument_data)

        # Attach investment to instrument
        result = instrument_service.attach_investment(instrument.id, investment.id)
        assert result is not None

        # Verify investment now has instrument_id
        stmt = select(Investment).where(Investment.id == investment.id)
        updated_investment = db_session.execute(stmt).scalars().one()
        assert updated_investment.instrument_id == instrument.id


class TestInstrumentComposition:
    """Composition is informational and anchored to the instrument."""

    def test_create_composition(self, db_session):
        """Create a composition (parent-child relationship)."""
        service = InvestmentCompositionService(db_session)

        # Create parent instrument (fund)
        instrument_service = InstrumentService(db_session)
        parent_data = InstrumentCreate(
            name="Parent Fund",
            asset_class="FUND",
            category_id=1,
            currency="EUR",
        )
        parent = instrument_service.create(parent_data)

        # Create child instrument (stock)
        child_data = InstrumentCreate(
            name="Child Stock",
            asset_class="STOCK",
            category_id=1,
            currency="USD",
        )
        child = instrument_service.create(child_data)

        result = service.upsert_composition(
            parent.id,
            CompositionUpsertRequest(
                items=[{"component_instrument_id": child.id, "weight": 100}],
                valid_from=date(2026, 11, 20),
            ),
        )

        assert result.components == 1
        assert result.total_weight == Decimal("100")

    def test_composition_does_not_affect_positions(self, db_session):
        """Compositions are informational only: no position or movement appears."""
        from sqlalchemy import func

        investment_service = InvestmentService(db_session)
        instrument_service = InstrumentService(db_session)
        composition_service = InvestmentCompositionService(db_session)

        # Create position
        inv_data = InvestmentCreateSchema(
            description="Test Investment",
            date=date(2026, 11, 20),
            currency="EUR",
            account_id=1,
            category_id=1,
        )
        investment = investment_service.create(inv_data)

        # Create instrument and attach position
        instrument_data = InstrumentCreate(
            name="Test Instrument",
            asset_class="ETF",
            category_id=1,
            currency="EUR",
        )
        instrument = instrument_service.create(instrument_data)
        instrument_service.attach_investment(instrument.id, investment.id)

        # Create composition (must not create any movement)
        child_data = InstrumentCreate(
            name="Child",
            asset_class="STOCK",
            category_id=1,
            currency="EUR",
        )
        child = instrument_service.create(child_data)

        comp_data = CompositionUpsertRequest(
            items=[{"component_instrument_id": child.id, "weight": 100}],
            valid_from=date(2026, 11, 20),
        )
        composition_service.upsert_composition(instrument.id, comp_data)

        stmt = select(Investment).where(Investment.id == investment.id)
        updated = db_session.execute(stmt).scalars().one()
        assert updated.instrument_id == instrument.id
        from models import InvestmentLog
        assert db_session.execute(
            select(func.count()).select_from(InvestmentLog)
        ).scalar_one() == 0

    def test_get_composition_by_instrument(self, db_session):
        """Get all compositions for a parent instrument."""
        composition_service = InvestmentCompositionService(db_session)
        instrument_service = InstrumentService(db_session)

        # Create parent
        parent_data = InstrumentCreate(
            name="Parent Fund",
            asset_class="FUND",
            category_id=1,
            currency="EUR",
        )
        parent = instrument_service.create(parent_data)

        # Create multiple children
        children = []
        for i in range(3):
            child_data = InstrumentCreate(
                name=f"Child {i}",
                asset_class="STOCK",
                category_id=1,
                currency="EUR",
            )
            child = instrument_service.create(child_data)
            children.append(child)

        composition_service.upsert_composition(
            parent.id,
            CompositionUpsertRequest(
                items=[
                    {
                        "component_instrument_id": child.id,
                        "weight": Decimal("33.3333"),
                    }
                    for child in children[:2]
                ] + [{
                    "component_instrument_id": children[2].id,
                    "weight": Decimal("33.3334"),
                }],
                valid_from=date(2026, 11, 20),
            ),
        )

        # Get compositions by instrument
        compositions = composition_service.get_current(parent.id)
        assert len(compositions) == 3
