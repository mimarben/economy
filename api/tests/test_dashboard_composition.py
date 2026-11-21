"""Dashboard coverage for investment-anchored analytical composition."""
from datetime import date
from decimal import Decimal

from models import (
    Instrument,
    InstrumentIdentifier,
    Investment,
    InvestmentComposition,
    InvestmentLog,
)
from services.investments.market_provider import MarketDataProvider, ProviderQuote
from services.investments.market_quote_service import MarketQuoteService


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


def _instrument(db_session, name, isin=None, asset_class="FUND"):
    instrument = Instrument(name=name, asset_class=asset_class, currency="EUR")
    db_session.add(instrument)
    db_session.flush()
    if isin:
        db_session.add(InstrumentIdentifier(
            instrument_id=instrument.id,
            identifier_type="ISIN",
            value=isin,
            is_primary=True,
        ))
    db_session.commit()
    return instrument


def _investment(db_session, *, name="Cartera", instrument_id=None, isin=None):
    investment = Investment(
        description=name,
        date=date(2026, 1, 1),
        currency="EUR",
        amount=Decimal("1000"),
        dedup_hash=f"hash-{name}-{instrument_id}-{isin}",
        account_id=1,
        category_id=1,
        instrument_id=instrument_id,
        isin=isin,
    )
    db_session.add(investment)
    db_session.commit()
    return investment


def _service(db_session):
    return MarketQuoteService(db_session, providers=[FakeProvider()])


def test_dashboard_keeps_components_with_the_real_investment(db_session):
    parent = _instrument(db_session, "Cartera Red", asset_class="MANAGED_PORTFOLIO")
    child = _instrument(db_session, "Vanguard U.S. 500", "IE0032126645")
    investment = _investment(db_session, instrument_id=parent.id)
    db_session.add(InvestmentComposition(
        parent_investment_id=investment.id,
        component_instrument_id=child.id,
        weight=Decimal("100"),
        valid_from=date(2026, 1, 1),
    ))
    db_session.commit()

    dashboard = _service(db_session).get_dashboard()

    assert len(dashboard.entries) == 1
    assert dashboard.entries[0].investment_id == investment.id
    assert dashboard.entries[0].has_composition is True
    assert dashboard.entries[0].composition[0].name == "Vanguard U.S. 500"
    assert dashboard.entries[0].composition[0].isin == "IE0032126645"


def test_component_quote_does_not_replace_parent_manual_valuation(db_session):
    parent = _instrument(db_session, "Cartera Red", asset_class="MANAGED_PORTFOLIO")
    child = _instrument(db_session, "Vanguard U.S. 500", "IE0032126645")
    investment = _investment(db_session, instrument_id=parent.id)
    db_session.add_all([
        InvestmentComposition(
            parent_investment_id=investment.id,
            component_instrument_id=child.id,
            weight=Decimal("100"),
            valid_from=date(2026, 1, 1),
        ),
        InvestmentLog(
            investment_id=investment.id,
            date=date(2026, 11, 20),
            current_value=Decimal("1250"),
            quantity=Decimal("1"),
            action="HOLD",
        ),
    ])
    db_session.commit()

    entry = _service(db_session).get_dashboard().entries[0]

    assert entry.current_value == Decimal("1250")
    assert entry.valuation_source == "manual"
    assert entry.unrealized_pl == Decimal("250")


def test_unidentified_component_is_visible_without_quote(db_session):
    parent = _instrument(db_session, "Naranja", asset_class="FUND")
    unidentified = _instrument(db_session, "Invesco Physical Gold")
    investment = _investment(db_session, instrument_id=parent.id)
    db_session.add(InvestmentComposition(
        parent_investment_id=investment.id,
        component_instrument_id=unidentified.id,
        weight=Decimal("100"),
        valid_from=date(2026, 1, 1),
    ))
    db_session.commit()

    item = _service(db_session).get_dashboard().entries[0].composition[0]
    assert item.isin is None
    assert item.quote_status == "unavailable"
