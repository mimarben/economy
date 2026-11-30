"""Dashboard coverage for instrument-anchored analytical composition."""
from datetime import date
from decimal import Decimal

from position_helpers import (
    add_movement,
    make_instrument,
    make_position,
    seed_quote,
)
from services.investments.market_provider import MarketDataProvider, ProviderQuote
from services.investments.market_quote_service import MarketQuoteService
from services.investments.position_service import PositionService

D1 = date(2026, 1, 1)
D2 = date(2026, 11, 20)


class FakeProvider(MarketDataProvider):
    @property
    def source_name(self):
        return "fake"

    def fetch_quote(self, isin, known_symbol=None):
        return ProviderQuote(
            isin=isin,
            symbol=f"SYM-{isin[:4]}",
            name=f"Fund {isin}",
            instrument_type="MUTUALFUND",
            currency="EUR",
            last_price=Decimal("110"),
            previous_close=Decimal("100"),
            source="fake",
        )


def _composition(parent, child, weight="100"):
    from models import InvestmentComposition

    return InvestmentComposition(
        instrument_id=parent.id,
        component_instrument_id=child.id,
        weight=Decimal(weight),
        valid_from=D1,
    )


def test_dashboard_shows_the_composition_of_the_instrument(db_session):
    parent = make_instrument(db_session, "Cartera Red", asset_class="MANAGED_PORTFOLIO")
    child = make_instrument(db_session, "Vanguard U.S. 500", "IE0032126645")
    position = make_position(db_session, parent)
    add_movement(db_session, position, "buy", D1, amount="1000")
    db_session.add(_composition(parent, child))
    db_session.commit()

    dashboard = MarketQuoteService(db_session, providers=[FakeProvider()]).get_dashboard()

    assert len(dashboard.entries) == 1
    entry = dashboard.entries[0]
    assert entry.investment_id == position.id
    assert entry.has_composition is True
    assert entry.composition[0].name == "Vanguard U.S. 500"
    assert entry.composition[0].isin == "IE0032126645"


def test_the_same_composition_serves_every_position_of_the_instrument(db_session):
    """The composition is defined once, on the product, not per position."""
    parent = make_instrument(db_session, "Cartera Red", asset_class="MANAGED_PORTFOLIO")
    child = make_instrument(db_session, "Vanguard U.S. 500", "IE0032126645")
    first = make_position(db_session, parent, name="first", when=D1)
    second = make_position(db_session, parent, name="second", when=D2)
    db_session.add(_composition(parent, child))
    db_session.commit()

    positions = PositionService(db_session, providers=[FakeProvider()]).list_positions().positions

    assert [item.has_composition for item in positions] == [True, True]


def test_a_plain_etf_has_no_composition(db_session):
    gold = make_instrument(db_session, "Invesco Physical Gold ETC", "IE00B579F325", asset_class="ETF")
    position = make_position(db_session, gold)
    add_movement(db_session, position, "buy", D1, quantity="14", price="312.30")
    seed_quote(db_session, gold, "319.12")

    entry = MarketQuoteService(db_session, providers=[FakeProvider()]).get_dashboard().entries[0]

    assert entry.has_composition is False
    assert entry.composition == []
    assert entry.value == Decimal("4467.68")
    assert entry.valuation_source == "market"


def test_component_quote_does_not_value_the_parent(db_session):
    """A cartera without its own quote is never worth 'units x child price'."""
    parent = make_instrument(db_session, "Cartera Red", asset_class="MANAGED_PORTFOLIO")
    child = make_instrument(db_session, "Vanguard U.S. 500", "IE0032126645")
    position = make_position(db_session, parent)
    add_movement(db_session, position, "buy", D1, amount="1000")
    add_movement(db_session, position, "hold", D2, current_value="1250.00")
    db_session.add(_composition(parent, child))
    db_session.commit()
    seed_quote(db_session, child, "110.00")

    entry = MarketQuoteService(db_session, providers=[FakeProvider()]).get_dashboard().entries[0]

    assert entry.value == Decimal("1250.00")
    assert entry.valuation_source == "bank"
    assert entry.total_pl == Decimal("250.00")
    assert entry.composition[0].last_price == Decimal("110.00")


def test_unidentified_component_is_visible_without_quote(db_session):
    parent = make_instrument(db_session, "Naranja")
    unidentified = make_instrument(db_session, "Invesco Physical Gold")
    position = make_position(db_session, parent)
    db_session.add(_composition(parent, unidentified))
    db_session.commit()

    item = MarketQuoteService(db_session, providers=[FakeProvider()]).get_dashboard().entries[0].composition[0]

    assert item.isin is None
    assert item.quote_status == "unavailable"
