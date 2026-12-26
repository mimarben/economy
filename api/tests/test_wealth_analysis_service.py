from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from models import Account, Bank, Saving, User
from models.core.enums import CurrencyEnum, UserRoleEnum
from services.summaries.wealth_analysis_service import WealthAnalysisService


def _user(name: str, dni: str):
    return User(
        name=name,
        surname1="Test",
        dni=dni,
        password="unused",
        active=True,
        role=UserRoleEnum.USER,
    )


def _position(
    investment_id: int,
    account_id: int,
    value,
    *,
    name: str = "Position",
    parent_investment_id=None,
    asset_class: str | None = "FUND",
    category_name: str | None = "Fondos Indexados",
    instrument_name: str | None = None,
    net_contributed=None,
    composition=None,
):
    return SimpleNamespace(
        investment_id=investment_id,
        name=name,
        instrument_name=instrument_name,
        category_name=category_name,
        asset_class=asset_class,
        account_id=account_id,
        parent_investment_id=parent_investment_id,
        currency="EUR",
        position_status="ACTIVE",
        value=None if value is None else Decimal(str(value)),
        net_contributed=Decimal(str(net_contributed if net_contributed is not None else value or 0)),
        has_composition=bool(composition),
        composition=composition or [],
    )


def test_analysis_splits_shared_accounts_between_holders_without_multiplying_total(
    db_session,
):
    bank = Bank(name="Shared Bank", cif="W10000000", active=True)
    miguel = _user("Miguel", "11111111A")
    silvia = _user("Silvia", "22222222B")
    carla = _user("Carla", "33333333C")
    shared_two = Account(
        name="Shared two",
        iban="ES1111111111111111111111",
        currency=CurrencyEnum.EUR,
        balance=Decimal("100.01"),
        balance_reconciled=True,
        active=True,
        bank=bank,
        users=[miguel, silvia],
    )
    shared_three = Account(
        name="Shared three",
        iban="ES2222222222222222222222",
        currency=CurrencyEnum.EUR,
        balance=Decimal("100.00"),
        balance_reconciled=True,
        active=True,
        bank=bank,
        users=[miguel, silvia, carla],
    )
    carla_only = Account(
        name="Carla only",
        iban="ES3333333333333333333333",
        currency=CurrencyEnum.EUR,
        balance=Decimal("60.00"),
        balance_reconciled=True,
        active=True,
        bank=bank,
        users=[carla],
    )
    deposit = Saving(
        description="Shared deposit",
        amount=Decimal("50.01"),
        date=date(2026, 1, 1),
        currency=CurrencyEnum.EUR,
        account=shared_two,
        is_term_deposit=True,
        maturity_date=date(2026, 12, 31),
        status="active",
    )
    db_session.add_all([shared_two, shared_three, carla_only, deposit])
    db_session.commit()

    def _fake_positions(user_id=None):
        return SimpleNamespace(positions=[
            _position(
                1, shared_two.id, "300.03",
                name="Equity fund", asset_class="STOCK",
                category_name="Acciones", net_contributed="250.01",
            ),
            _position(
                2, shared_three.id, "30.00",
                name="Bitcoin", asset_class="CRYPTO",
                category_name="Cripto", net_contributed="20.00",
            ),
        ])

    service = WealthAnalysisService(db_session)
    service.position_service = SimpleNamespace(list_positions=_fake_positions)

    result = service.get_analysis()

    assert result.totals.cash == Decimal("260.01")
    assert result.totals.deposits == Decimal("50.01")
    assert result.totals.investments == Decimal("330.03")
    assert result.totals.known_capital == Decimal("640.05")
    assert result.totals.investment_items == 2
    assert result.allocation.equity == Decimal("300.03")
    assert result.allocation.other == Decimal("30.00")
    assert result.allocation.cash == Decimal("260.01")
    assert result.allocation.deposits == Decimal("50.01")

    holders = {holder.first_name: holder for holder in result.holders}
    assert set(holders) == {"Miguel", "Silvia", "Carla"}

    miguel_holder = holders["Miguel"]
    assert miguel_holder.total == Decimal("268.38")
    assert miguel_holder.cash == Decimal("83.35")
    assert miguel_holder.deposits == Decimal("25.01")
    assert miguel_holder.investments == Decimal("160.02")
    assert miguel_holder.allocation.equity == Decimal("150.02")
    assert miguel_holder.allocation.other == Decimal("10.00")

    silvia_holder = holders["Silvia"]
    assert silvia_holder.total == Decimal("268.34")
    assert silvia_holder.cash == Decimal("83.33")
    assert silvia_holder.deposits == Decimal("25.00")
    assert silvia_holder.investments == Decimal("160.01")
    assert silvia_holder.allocation.equity == Decimal("150.01")
    assert silvia_holder.allocation.other == Decimal("10.00")

    carla_holder = holders["Carla"]
    assert carla_holder.total == Decimal("103.33")
    assert carla_holder.cash == Decimal("93.33")
    assert carla_holder.investments == Decimal("10.00")
    assert carla_holder.allocation.other == Decimal("10.00")

    assert (
        miguel_holder.total + silvia_holder.total + carla_holder.total
        == result.totals.known_capital
    )

    miguel_shared = next(
        account for account in miguel_holder.accounts
        if account.account_name == "Shared two"
    )
    assert miguel_shared.is_shared is True
    assert miguel_shared.share_pct == Decimal("50.00")
    assert miguel_shared.owner_names == ["Miguel Test", "Silvia Test"]
    assert miguel_shared.cash_total == Decimal("100.01")
    assert miguel_shared.cash == Decimal("50.01")
    assert miguel_shared.deposits_total == Decimal("50.01")
    assert miguel_shared.deposits == Decimal("25.01")

    three_holder = next(
        account for account in carla_holder.accounts
        if account.account_name == "Shared three"
    )
    assert three_holder.share_pct == Decimal("33.33")
    assert three_holder.cash == Decimal("33.33")

    assert [line.amount for line in miguel_holder.deposits_list] == [Decimal("25.01")]
    assert [line.amount for line in silvia_holder.deposits_list] == [Decimal("25.00")]
    holding_names = {line.name for line in carla_holder.holdings}
    assert holding_names == {"Bitcoin"}


def test_analysis_classifies_grouped_portfolio_once_by_its_children(db_session):
    bank = Bank(name="Class Bank", cif="W20000000", active=True)
    user = _user("Miguel", "44444444D")
    account = Account(
        name="Broker",
        iban="ES4444444444444444444444",
        currency=CurrencyEnum.EUR,
        balance=Decimal("0"),
        balance_reconciled=True,
        active=True,
        bank=bank,
        users=[user],
    )
    db_session.add(account)
    db_session.commit()

    positions = [
        _position(
            10, account.id, "100.00",
            name="Cartera Mixta", parent_investment_id=None,
            asset_class=None, category_name="Carteras",
        ),
        _position(
            11, account.id, "60.00",
            name="Vanguard U.S. 500", instrument_name="Vanguard U.S. 500 Stock Index Fund",
            parent_investment_id=10, category_name="Fondos Indexados",
        ),
        _position(
            12, account.id, "40.00",
            name="iBonds 2027", instrument_name="iShares iBonds Dec 2027",
            parent_investment_id=10, category_name="Fondo de Inversión Fija",
        ),
    ]
    service = WealthAnalysisService(db_session)
    service.position_service = SimpleNamespace(
        list_positions=lambda user_id=None: SimpleNamespace(positions=positions)
    )

    result = service.get_analysis()

    assert result.totals.investments == Decimal("100.00")
    assert result.totals.investment_items == 1
    assert result.allocation.equity == Decimal("60.00")
    assert result.allocation.fixed_income == Decimal("40.00")

    holder = result.holders[0]
    assert holder.investments == Decimal("100.00")
    assert holder.allocation.equity == Decimal("60.00")
    assert holder.allocation.fixed_income == Decimal("40.00")
    assert len(holder.holdings) == 1
    assert holder.holdings[0].name == "Cartera Mixta"
    assert holder.holdings[0].bucket == "mixed"
    assert holder.holdings[0].value == Decimal("100.00")


def test_analysis_scopes_holder_pages_for_regular_user(db_session):
    bank = Bank(name="Scope Bank", cif="W30000000", active=True)
    miguel = _user("Miguel", "55555555E")
    silvia = _user("Silvia", "66666666F")
    shared = Account(
        name="Shared",
        iban="ES5555555555555555555555",
        currency=CurrencyEnum.EUR,
        balance=Decimal("80.00"),
        balance_reconciled=True,
        active=True,
        bank=bank,
        users=[miguel, silvia],
    )
    db_session.add(shared)
    db_session.commit()

    service = WealthAnalysisService(db_session)
    service.position_service = SimpleNamespace(
        list_positions=lambda user_id=None: SimpleNamespace(positions=[])
    )

    result = service.get_analysis(miguel.id)

    assert result.totals.cash == Decimal("80.00")
    assert [holder.first_name for holder in result.holders] == ["Miguel"]
    assert result.holders[0].cash == Decimal("40.00")
