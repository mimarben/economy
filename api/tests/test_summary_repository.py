from datetime import date
from decimal import Decimal

from models import Investment, InvestmentLog
from models.core.enums import ActionEnum
from position_helpers import seed_book
from repositories.summaries.summary_repository import SummaryRepository


def test_investment_category_totals_include_active_positions(db_session):
    _, account, category = seed_book(db_session)
    investment = Investment(
        description="Test position",
        date=date(2026, 1, 1),
        currency="EUR",
        dedup_hash="summary-test-position",
        account_id=account.id,
        category_id=category.id,
    )
    db_session.add(investment)
    db_session.flush()
    db_session.add(
        InvestmentLog(
            investment_id=investment.id,
            source_account_id=investment.account_id,
            date=date(2026, 1, 15),
            action=ActionEnum.BUY,
            invested_amount=Decimal("125.50"),
            currency="EUR",
        )
    )
    db_session.commit()

    totals = SummaryRepository(db_session).get_totals_by_category(
        date(2026, 1, 1),
        date(2026, 1, 31),
        category_type="investment",
    )

    assert totals == [(category.id, category.name, "investment", 125.5)]
