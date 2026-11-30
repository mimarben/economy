"""Regression coverage for the instrument-composition domain."""
from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from models import Investment, InvestmentComposition, InvestmentLog, MarketQuoteHistory
from position_helpers import make_instrument, make_position
from schemas.investments.investment_composition_schema import (
    CompositionUpsertRequest,
)
from services.investments.investment_composition_service import (
    InvestmentCompositionService,
)

D1 = date(2026, 1, 1)


def test_fondo_naranja_supports_thirteen_components_including_unidentified(db_session):
    main = make_instrument(
        db_session,
        "Fondo Naranja 75/25 ING",
        isin="ES0116396005",
    )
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
        component = make_instrument(db_session, name)
        payload_items.append({
            "component_instrument_id": component.id,
            "weight": weight,
        })

    summary = InvestmentCompositionService(db_session).upsert_composition(
        main.id,
        CompositionUpsertRequest(
            items=payload_items,
            valid_from=D1,
        ),
    )

    assert summary.instrument_id == main.id
    assert summary.components == 13
    assert summary.total_weight == Decimal("100.0000")
    assert summary.is_complete is True
    unidentified = db_session.execute(
        select(Instrument).where(Instrument.id != main.id)
    ).scalars().all()
    assert all(component.isin is None for component in unidentified)


def test_cartera_red_components_are_not_portfolio_positions(db_session):
    cartera = make_instrument(
        db_session, "Cartera Red MyInvestor", asset_class="MANAGED_PORTFOLIO"
    )
    position = make_position(db_session, cartera, description="MyI: Cartera Red")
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
        instrument = make_instrument(db_session, name, isin)
        items.append({
            "component_instrument_id": instrument.id,
            "weight": weight,
        })

    InvestmentCompositionService(db_session).upsert_composition(
        cartera.id,
        CompositionUpsertRequest(items=items, valid_from=D1),
    )

    assert db_session.execute(select(func.count()).select_from(Investment)).scalar_one() == 1
    assert db_session.execute(
        select(func.count()).select_from(InvestmentComposition)
    ).scalar_one() == 7
    assert position.instrument_id == cartera.id
    assert cartera.isin is None


def test_the_instrument_must_exist(db_session):
    component = make_instrument(db_session, "Vanguard U.S. 500", "IE0032126645")

    with pytest.raises(ValueError, match="INSTRUMENT_NOT_FOUND"):
        InvestmentCompositionService(db_session).upsert_composition(
            999,
            CompositionUpsertRequest(
                items=[{"component_instrument_id": component.id, "weight": "100"}],
                valid_from=D1,
            ),
        )


def test_an_instrument_is_not_a_component_of_itself(db_session):
    instrument = make_instrument(db_session, "Matryoshka ETF", "IE00B4L5Y983", asset_class="ETF")

    with pytest.raises(ValueError, match="COMPONENT_IS_PARENT"):
        InvestmentCompositionService(db_session).upsert_composition(
            instrument.id,
            CompositionUpsertRequest(
                items=[{"component_instrument_id": instrument.id, "weight": "100"}],
                valid_from=D1,
            ),
        )


def test_component_quote_never_creates_a_movement(db_session):
    component = make_instrument(
        db_session,
        "Vanguard U.S. 500",
        "IE0032126645",
    )
    parent = make_instrument(db_session, "Cartera Red MyInvestor", asset_class="MANAGED_PORTFOLIO")
    db_session.add(InvestmentComposition(
        instrument_id=parent.id,
        component_instrument_id=component.id,
        weight=Decimal("100"),
        valid_from=D1,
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
