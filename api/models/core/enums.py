import enum


class CurrencyEnum(str, enum.Enum):
    EUR = "EUR"
    USD = "USD"
    JPY = "JPY"
    BTC = "BTC"
    ETH = "ETH"
    USDC = "USDC"
    DOGE = "DOGE"
    LTC = "LTC"
    XRP = "XRP"
    XLM = "XLM"
    ADA = "ADA"
    DOT = "DOT"
    SOL = "SOL"
    SHIB = "SHIB"
    TRX = "TRX"


class RoleEnum(str, enum.Enum):
    HUSBAND = "husband"
    WIFE = "wife"
    CHILD = "child"
    OTHER = "other"


class SourceTypeEnum(str, enum.Enum):
    INCOME = "income"
    SAVING = "saving"
    INVESTMENT = "investment"
    EXPENSE = "expense"
    OTHER = "other"


class ActionEnum(str, enum.Enum):
    BUY = "buy"
    SELL = "sell"
    TRANSFER = "transfer"
    DEPOSIT = "deposit"
    WITHDRAW = "withdraw"
    HOLD = "hold"
    DIVIDEND = "dividend"
    INTEREST = "interest"
    FEE = "fee"
    SPLIT = "split"
    ADJUSTMENT = "adjustment"


class UserRoleEnum(str, enum.Enum):
    ADMIN = "administrator"
    EDITOR = "editor"
    USER = "user"
    GUEST = "guest"


class TransactionEnum(str, enum.Enum):
    """Types of transactions for categorization rules."""
    EXPENSE = "expense"
    INCOME = "income"
    INVESTMENT = "investment"


class SavingStatusEnum(str, enum.Enum):
    ACTIVE = "active"
    MATURED = "matured"


class CardTypeEnum(str, enum.Enum):
    CREDIT = "credit"
    DEBIT = "debit"
    REVOLVING = "revolving"


class AccountWealthTypeEnum(str, enum.Enum):
    BANK = "bank"
    INVESTMENT = "investment"
    MIXED = "mixed"


class MarketEnum(str, enum.Enum):
    """MIC codes for the most common exchanges / trading venues."""
    XETR = "XETR"   # Xetra (Frankfurt)
    XNAS = "XNAS"   # Nasdaq
    XLON = "XLON"   # London Stock Exchange
    XPAR = "XPAR"   # Euronext Paris
    XMAD = "XMAD"   # Bolsa de Madrid
    XAMS = "XAMS"   # Euronext Amsterdam
    XMIL = "XMIL"   # Borsa Italiana (Milan)
    XTOK = "XTOK"   # Tokyo Stock Exchange
    XKRX = "XKRX"   # Korea Exchange
    XSHG = "XSHG"   # Shanghai Stock Exchange
    XHKG = "XHKG"   # Hong Kong Stock Exchange
    XASX = "XASX"   # Australian Securities Exchange
    XSIX = "XSIX"   # SIX Swiss Exchange (Zurich)
    XTSX = "XTSX"   # Toronto Stock Exchange
    XNYS = "XNYS"   # New York Stock Exchange (NYSE)
    XNAV = "XNAV"   # Nasdaq Nordic (Copenhagen/Stockholm/Helsinki)
    OTHER = "OTHER"  # Otros / desconocido