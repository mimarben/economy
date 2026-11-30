"""Positions without a catalog instrument (managed portfolios, crypto, cash).

These positions cannot have a market quote, so the dashboard must still show
them and value them with the latest valuation recorded from the bank
(action ``hold``).

All tests run against the in-memory SQLite session from conftest and a
fake provider, so no network access is involved.
"""
from datetime import date, datetime
from decimal import Decimal

from position_helpers import add_movement, make_position, seed_book, seed_quote
from services.investments.market_provider import MarketDataProvider, ProviderQuote
from services.investments.market_quote_service import MarketQuoteService

D1 = date(2026, 1, 10)
D2 = date(2026, 11, 15)


class FakeProvider(MarketDataProvider):
    """Scripted provider: returns canned quotes and counts calls."""

    def __init__(self, quotes: dict):
        self.quotes = quotes
        self.calls: list[str] = []

    @property
    def source_name(self) -> str:
        return "fake"

    def fetch_quote(self, isin: str, known_symbol: str | None = None):
        self.calls.append(isin)
        return self.quotes.get(isin)


def _service(db_session, quotes: dict | None = None) -> MarketQuoteService:
    return MarketQuoteService(db_session, providers=[FakeProvider(quotes or {})])


class TestUnquotedEntries:
    def test_position_without_instrument_appears_with_bank_valuation(self, db_session):
        """Cartera Naranja / Criptan style: no instrument, value from the bank."""
        position = make_position(db_session, None, description="Cartera Naranja")
        add_movement(db_session, position, "buy", D1, amount="1000")
        add_movement(db_session, position, "hold", D2, current_value="1120.00")

        dashboard = _service(db_session).get_dashboard()

        assert len(dashboard.unquoted_entries) == 1
        entry = dashboard.unquoted_entries[0]
        assert entry.investment_id == position.id
        assert entry.name == "Cartera Naranja"
        assert entry.total_contributed == Decimal("1000.00")
        assert entry.reported_value == Decimal("1120.00")
        assert entry.value == Decimal("1120.00")
        assert entry.valuation_source == "bank"
        assert entry.unrealized_pl == Decimal("120.00")
        assert entry.total_pl == Decimal("120.00")

    def test_total_contributed_counts_them(self, db_session):
        position = make_position(db_session, None, description="Criptan BTC")
        add_movement(db_session, position, "buy", D1, amount="500")

        dashboard = _service(db_session).get_dashboard()

        assert dashboard.total_contributed == Decimal("500.00")
        assert dashboard.without_isin_count == 1
        assert dashboard.without_isin_amount == Decimal("500.00")

    def test_without_valuation_has_no_value_but_is_listed(self, db_session):
        position = make_position(db_session, None, description="Criptan ETH")
        add_movement(db_session, position, "buy", D1, amount="300")

        dashboard = _service(db_session).get_dashboard()

        entry = dashboard.unquoted_entries[0]
        assert entry.units is None
        assert entry.reported_value is None
        assert entry.value is None
        assert entry.unrealized_pl is None
        assert dashboard.total_market_value is None
        assert dashboard.total_unrealized_pl is None

    def test_latest_bank_valuation_wins(self, db_session):
        position = make_position(db_session, None, description="Cartera Naranja")
        add_movement(db_session, position, "hold", date(2026, 6, 30), current_value="1050.00")
        add_movement(db_session, position, "hold", D2, current_value="1180.00")

        dashboard = _service(db_session).get_dashboard()

        assert dashboard.entries[0].reported_value == Decimal("1180.00")

    def test_soft_deleted_position_excluded(self, db_session):
        position = make_position(db_session, None, description="Cartera vieja")
        position.deleted_at = datetime(2026, 2, 1)
        db_session.commit()

        dashboard = _service(db_session).get_dashboard()

        assert dashboard.unquoted_entries == []
        assert dashboard.total_contributed == Decimal("0")

    def test_positions_with_instrument_are_not_listed_as_unquoted(self, db_session):
        from position_helpers import make_instrument

        instrument = make_instrument(db_session, "Fondo con ISIN", "IE00B83YJG36")
        make_position(db_session, instrument)

        dashboard = _service(db_session).get_dashboard()

        assert dashboard.unquoted_entries == []
        assert len(dashboard.entries) == 1
        assert dashboard.entries[0].isin == "IE00B83YJG36"

    def test_crypto_currency_renders_as_plain_code(self, db_session):
        """CurrencyEnum crypto values are tuples; the API must return 'BTC'."""
        from models import Investment

        _, account, category = seed_book(db_session)
        position = Investment(
            description="Criptan BTC",
            date=D1,
            currency="BTC",
            dedup_hash="hash-btc-1",
            account_id=account.id,
            category_id=category.id,
        )
        db_session.add(position)
        db_session.commit()

        dashboard = _service(db_session).get_dashboard()

        assert dashboard.entries[0].currency == "BTC"

    def test_quote_of_another_currency_never_values_the_position(self, db_session):
        """261.93 USD for a EUR position must not read as the position value."""
        from position_helpers import make_instrument

        instrument = make_instrument(db_session, "Gold", "IE00B579F325", asset_class="ETF")
        position = make_position(db_session, instrument)
        add_movement(db_session, position, "buy", D1, quantity="14", price="312.30")
        seed_quote(db_session, instrument, "261.93", currency="USD")

        entry = _service(db_session).get_dashboard().entries[0]

        assert entry.quote_status == "currency_mismatch"
        assert entry.last_price == Decimal("261.93"), "the quote is shown, not applied"
        assert entry.value is None
        assert entry.unrealized_pl is None


class TestUnquotedScoping:
    """D8: regular users only see their accounts; admin (None) sees all."""

    def _seed_users_and_accounts(self, db_session):
        from models import Account, AccountUser, Bank, User, UserRoleEnum
        from services.core.security_service import hash_password

        user1 = User(name="U1", surname1="T", dni="11111111H", email="u1@test.com",
                     active=True, password=hash_password("Password1!"), role=UserRoleEnum.USER)
        user2 = User(name="U2", surname1="T", dni="22222222J", email="u2@test.com",
                     active=True, password=hash_password("Password1!"), role=UserRoleEnum.USER)
        db_session.add_all([user1, user2])
        db_session.commit()

        bank = Bank(name="Test Bank", description="T", active=True, cif="B12345678")
        db_session.add(bank)
        db_session.commit()
        account1 = Account(name="A1", iban="ES1111111111111111111111",
                           currency="EUR", active=True, bank_id=bank.id)
        account2 = Account(name="A2", iban="ES2222222222222222222222",
                           currency="EUR", active=True, bank_id=bank.id)
        db_session.add_all([account1, account2])
        db_session.commit()
        db_session.add_all([
            AccountUser(account_id=account1.id, user_id=user1.id),
            AccountUser(account_id=account2.id, user_id=user2.id),
        ])
        db_session.commit()
        return user1, user2, account1, account2

    def test_positions_filtered_by_user(self, db_session):
        from models import InvestmentsCategory

        user1, user2, account1, account2 = self._seed_users_and_accounts(db_session)
        category = InvestmentsCategory(name="Test Cat", description="Desc", active=True)
        db_session.add(category)
        db_session.flush()
        first = make_position(
            db_session, None, name="u1", account=account1, category=category,
            description="Cartera User1",
        )
        second = make_position(
            db_session, None, name="u2", account=account2, category=category,
            description="Cripto User2",
        )
        add_movement(db_session, first, "buy", D1, amount="1000")
        add_movement(db_session, second, "buy", D1, amount="2000")

        service = _service(db_session)

        user1_dash = service.get_dashboard(user_id=user1.id)
        assert [e.name for e in user1_dash.unquoted_entries] == ["Cartera User1"]
        assert user1_dash.total_contributed == Decimal("1000.00")

        user2_dash = service.get_dashboard(user_id=user2.id)
        assert [e.name for e in user2_dash.unquoted_entries] == ["Cripto User2"]

        admin_dash = service.get_dashboard(user_id=None)
        assert len(admin_dash.unquoted_entries) == 2
        assert admin_dash.total_contributed == Decimal("3000.00")
