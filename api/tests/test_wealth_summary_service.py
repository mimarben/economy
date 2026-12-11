from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from models import Account, Bank, Saving, User
from models.core.enums import (
    AccountWealthTypeEnum,
    CurrencyEnum,
    UserRoleEnum,
)
from services.summaries.wealth_summary_service import WealthSummaryService


def _user(name: str, dni: str):
    return User(
        name=name,
        surname1="Test",
        dni=dni,
        password="unused",
        active=True,
        role=UserRoleEnum.USER,
    )


def test_wealth_summary_groups_shared_account_once_and_excludes_unreconciled_cash(
    db_session,
):
    bank = Bank(name="Wealth Bank", cif="W00000000", active=True)
    miguel = _user("Miguel", "11111111A")
    silvia = _user("Silvia", "22222222B")
    shared = Account(
        name="Shared",
        iban="ES1111111111111111111111",
        currency=CurrencyEnum.EUR,
        balance=Decimal("1000"),
        balance_reconciled=True,
        active=True,
        bank=bank,
        users=[miguel, silvia],
    )
    private = Account(
        name="Private",
        iban="ES2222222222222222222222",
        currency=CurrencyEnum.EUR,
        balance=Decimal("999"),
        balance_reconciled=False,
        active=True,
        bank=bank,
        users=[miguel],
    )
    deposit = Saving(
        description="Deposit",
        amount=Decimal("500"),
        date=date(2026, 1, 1),
        currency=CurrencyEnum.EUR,
        account=shared,
        is_term_deposit=True,
        maturity_date=date(2026, 12, 31),
        status="active",
    )
    db_session.add_all([shared, private, deposit])
    db_session.commit()

    service = WealthSummaryService(db_session)
    service.position_service = SimpleNamespace(
        list_positions=lambda user_id=None: SimpleNamespace(positions=[
            SimpleNamespace(
                parent_investment_id=None,
                account_id=shared.id,
                currency="EUR",
                value=Decimal("2000"),
                position_status="ACTIVE",
            ),
            SimpleNamespace(
                parent_investment_id=None,
                account_id=private.id,
                currency="EUR",
                value=None,
                position_status="ACTIVE",
            ),
        ])
    )

    result = service.get_summary()

    assert result.totals.cash == Decimal("1000")
    assert result.totals.deposits == Decimal("500")
    assert result.totals.investments == Decimal("2000")
    assert result.totals.known_capital == Decimal("3500")
    assert result.totals.investment_items == 2
    assert result.totals.unreconciled_accounts == 1
    assert result.totals.unvalued_positions == 1
    assert len(result.owners) == 2
    shared_owner = next(
        owner for owner in result.owners
        if owner.owner_name == "Miguel Test + Silvia Test"
    )
    shared_account = next(
        account for account in result.accounts
        if account.account_name == "Shared"
    )
    assert shared_account.owner_ids == [miguel.id, silvia.id]
    assert shared_account.owner_names == ["Miguel Test", "Silvia Test"]
    assert shared_owner.account_count == 1
    assert shared_owner.known_capital == Decimal("3500")
    assert shared_owner.investment_items == 1


def test_wealth_summary_excludes_custody_balance_from_cash(db_session):
    bank = Bank(name="Custody Bank", cif="W00000001", active=True)
    miguel = _user("Miguel", "55555555D")
    custody = Account(
        name="Broker custody",
        iban="ES5555555555555555555555",
        currency=CurrencyEnum.EUR,
        balance=Decimal("30000"),
        balance_reconciled=True,
        wealth_type=AccountWealthTypeEnum.INVESTMENT,
        active=True,
        bank=bank,
        users=[miguel],
    )
    db_session.add_all([custody])
    db_session.commit()

    service = WealthSummaryService(db_session)
    service.position_service = SimpleNamespace(
        list_positions=lambda user_id=None: SimpleNamespace(positions=[
            SimpleNamespace(
                parent_investment_id=None,
                account_id=custody.id,
                currency="EUR",
                value=Decimal("28000"),
                position_status="ACTIVE",
            ),
        ])
    )

    result = service.get_summary()

    assert result.totals.cash == Decimal("0")
    assert result.totals.investments == Decimal("28000")
    assert result.totals.known_capital == Decimal("28000")
    assert result.accounts[0].wealth_type == "investment"


def test_wealth_summary_scopes_accounts_to_user(db_session):
    bank = Bank(name="Scoped Bank", cif="S00000000", active=True)
    miguel = _user("Miguel", "33333333C")
    silvia = _user("Silvia", "44444444D")
    miguel_account = Account(
        name="Miguel account",
        iban="ES3333333333333333333333",
        currency=CurrencyEnum.EUR,
        balance=Decimal("100"),
        balance_reconciled=True,
        active=True,
        bank=bank,
        users=[miguel],
    )
    silvia_account = Account(
        name="Silvia account",
        iban="ES4444444444444444444444",
        currency=CurrencyEnum.EUR,
        balance=Decimal("200"),
        balance_reconciled=True,
        active=True,
        bank=bank,
        users=[silvia],
    )
    db_session.add_all([miguel_account, silvia_account])
    db_session.commit()

    service = WealthSummaryService(db_session)
    service.position_service = SimpleNamespace(
        list_positions=lambda user_id=None: SimpleNamespace(positions=[])
    )

    result = service.get_summary(miguel.id)

    assert [row.account_name for row in result.accounts] == ["Miguel account"]
    assert result.totals.known_capital == Decimal("100")
