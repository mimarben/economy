"""Shared builders for the investment tests.

Not a test module: the other tests import these to create a book (bank,
account, investment category), catalog instruments, positions, movements and
cached quotes without going through the HTTP layer.
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select

from models import (
    Account,
    Bank,
    Instrument,
    Investment,
    InvestmentLog,
    InvestmentsCategory,
    MarketQuote,
)


def _decimal(value):
    return Decimal(str(value)) if value is not None else None


def seed_book(db) -> tuple[Bank, Account, InvestmentsCategory]:
    """Bank, account and investment category a position can point to
    (created once per session)."""
    bank = db.execute(select(Bank)).scalars().first()
    if bank is None:
        bank = Bank(name="Test Bank", description="Test", active=True, cif="B12345678")
        db.add(bank)
        db.commit()
        db.add(Account(
            name="Account 1", iban="ES1111111111111111111111",
            currency="EUR", active=True, bank_id=bank.id,
        ))
        db.add(InvestmentsCategory(name="Test Cat", description="Desc", active=True))
        db.commit()
    account = db.execute(select(Account)).scalars().first()
    category = db.execute(select(InvestmentsCategory)).scalars().first()
    return bank, account, category


def make_instrument(
    db,
    name,
    isin=None,
    asset_class="FUND",
    ticker=None,
    exchange=None,
    quote_currency=None,
) -> Instrument:
    instrument = Instrument(
        name=name,
        asset_class=asset_class,
        currency="EUR",
        isin=isin,
        ticker=ticker,
        exchange=exchange,
        quote_currency=quote_currency,
    )
    db.add(instrument)
    db.commit()
    return instrument


def make_position(
    db,
    instrument=None,
    name="Position",
    account=None,
    category=None,
    when: date = date(2026, 1, 1),
    description=None,
) -> Investment:
    """A position (what ``investments`` is now)."""
    if account is None or category is None:
        _, account, category = seed_book(db)
    existing = db.execute(select(func.count()).select_from(Investment)).scalar_one()
    position = Investment(
        description=description or f"{name} {instrument.id if instrument else '-'}",
        date=when,
        currency="EUR",
        dedup_hash=f"hash-{name}-{when}-{account.id}-{existing}",
        account_id=account.id,
        category_id=category.id,
        instrument_id=instrument.id if instrument else None,
    )
    db.add(position)
    db.commit()
    return position


def add_movement(
    db,
    position,
    action,
    when: date,
    quantity=None,
    price=None,
    fees=None,
    amount=None,
    current_value=None,
    note=None,
) -> InvestmentLog:
    """Insert a log row directly (bypasses the service validation)."""
    log = InvestmentLog(
        investment_id=position.id,
        source_account_id=position.account_id,
        date=when,
        action=action,
        quantity=_decimal(quantity),
        price_per_unit=_decimal(price),
        fees=_decimal(fees),
        invested_amount=_decimal(amount),
        current_value=_decimal(current_value),
        note=note,
        origin="manual",
        currency="EUR",
    )
    db.add(log)
    db.commit()
    return log


def seed_quote(
    db,
    instrument,
    last_price,
    prev_close=None,
    currency="EUR",
    source="fake",
    symbol=None,
) -> MarketQuote:
    """Cached quote of an instrument (no provider call)."""
    row = MarketQuote(
        instrument_id=instrument.id,
        isin=instrument.isin,
        symbol=symbol or instrument.ticker or f"SYM-{instrument.id}",
        name=instrument.name,
        instrument_type=instrument.asset_class,
        currency=currency,
        last_price=_decimal(last_price),
        previous_close=_decimal(prev_close),
        source=source,
        fetched_at=datetime.utcnow(),
        quoted_at=datetime.utcnow(),
        price_type="EOD",
    )
    db.add(row)
    db.commit()
    return row
