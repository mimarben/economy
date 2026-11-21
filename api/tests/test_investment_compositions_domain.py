"""Regression coverage for the investment-composition domain."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import func, select

from models import (
    Instrument,
    InstrumentIdentifier,
    Investment,
    InvestmentComposition,
    InvestmentLog,
    MarketQuoteHistory,
)
from schemas.investments.investment_composition_schema import (
    CompositionUpsertRequest,
)
from services.investments.investment_composition_service import (
    InvestmentCompositionService,
)


def _instrument(db_session, name, isin=None, asset_class="FUND"):
    instrument = Instrument(
        name=name,
        asset_class=asset_class,
        currency="EUR",
    )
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


def _investment(db_session, name, instrument=None):
    investment = Investment(
        description=name,
        date=date(2026, 1, 1),
        currency="EUR",
        amount=Decimal("10000"),
        dedup_hash=f"hash-{name}",
        account_id=1,
        category_id=1,
        instrument_id=instrument.id if instrument else None,
        isin="ES0116396005" if instrument else None,
    )
    db_session.add(investment)
    db_session.commit()
    return investment


def test_fondo_naranja_supports_thirteen_components_including_unidentified(db_session):
    main = _instrument(
        db_session,
        "Fondo Naranja 75/25 ING",
        isin="ES0116396005",
    )
    investment = _investment(db_session, main.name, main)
    weighted_names = [
        ("Invesco Physical Gold", "5.00"),
        ("Amundi Index Euro Corporate SRI DR", "2.00"),
        ("Amundi US Corp Bonds SRI", "3.00"),
        ("CSIF Emerging Markets Gov Bonds", "2.00"),
        ("Vanguard US Gov Bonds", "7.00"),
        ("Amundi EUR GVT TILTED GRN BD", "6.00"),
        ("Amundi MSCI Emerging Markets ESG Broad Transition", "7.50"),
        ("Amundi MSCI EMU SRI", "5.00"),
        ("Amundi MSCI Europe SRI", "10.00"),
        ("iShares MSCI Japan SRI", "3.75"),
        ("Amundi S&P 500 Screened UCITS ETF", "20.00"),
        ("Amundi MSCI USA ESG Broad Transition UCITS ETF", "20.00"),
        ("S&P 500 ESG Leaders UCITS ETF", "8.75"),
    ]
    payload_items = []
    for name, weight in weighted_names:
        component = _instrument(db_session, name)
        payload_items.append({
            "component_instrument_id": component.id,
            "weight": weight,
        })

    summary = InvestmentCompositionService(db_session).upsert_composition(
        investment.id,
        CompositionUpsertRequest(
            items=payload_items,
            valid_from=date(2026, 1, 1),
        ),
    )

    assert summary.components == 13
    assert summary.total_weight == Decimal("100.0000")
    assert summary.is_complete is True
    unidentified = db_session.execute(
        select(Instrument).where(Instrument.id != main.id)
    ).scalars().all()
    assert all(not component.identifiers for component in unidentified)


def test_cartera_red_components_are_not_portfolio_positions(db_session):
    investment = _investment(db_session, "Cartera Red MyInvestor")
    components = [
        ("iShares Developed Real Estate", "IE00B83YJG36", "5"),
        ("Vanguard U.S. 500", "IE0032126645", "31"),
        ("iShares Japan", "IE00B6RVWW34", "5"),
        ("Schroder Frontier Markets", "LU0968301142", "6"),
        ("Amundi Emerging Markets", "LU0996175948", "20"),
        ("Amundi Europe", "LU0389811539", "27"),
        ("Vanguard Global Small-Cap", "IE00B42W4L06", "6"),
    ]
    items = []
    for name, isin, weight in components:
        instrument = _instrument(db_session, name, isin)
        items.append({
            "component_instrument_id": instrument.id,
            "weight": weight,
        })

    InvestmentCompositionService(db_session).upsert_composition(
        investment.id,
        CompositionUpsertRequest(items=items, valid_from=date(2026, 1, 1)),
    )

    assert db_session.execute(select(func.count()).select_from(Investment)).scalar_one() == 1
    assert db_session.execute(
        select(func.count()).select_from(InvestmentComposition)
    ).scalar_one() == 7
    assert investment.isin is None
    assert investment.instrument_id is None


def test_component_quote_never_creates_investment_valuation(db_session):
    component = _instrument(
        db_session,
        "Vanguard U.S. 500",
        "IE0032126645",
    )
    investment = _investment(db_session, "Cartera Red MyInvestor")
    db_session.add(InvestmentComposition(
        parent_investment_id=investment.id,
        component_instrument_id=component.id,
        weight=Decimal("100"),
        valid_from=date(2026, 1, 1),
    ))
    db_session.add(MarketQuoteHistory(
        instrument_id=component.id,
        price=Decimal("42.5"),
        currency="EUR",
        quoted_at=datetime(2026, 11, 20),
        source="eulerpool",
    ))
    db_session.commit()

    assert db_session.execute(
        select(func.count()).select_from(InvestmentLog)
    ).scalar_one() == 0
