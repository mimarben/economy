from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP


CENT = Decimal("0.01")


def add_months(value: date, months: int) -> date:
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, monthrange(year, month)[1])
    return date(year, month, day)


def calculate_deposit(
    principal: Decimal,
    opening_date: date,
    maturity_date: date,
    annual_interest_rate: Decimal,
    tax_rate: Decimal,
) -> dict[str, Decimal]:
    days = (maturity_date - opening_date).days
    if days <= 0:
        raise ValueError("MATURITY_DATE_MUST_BE_AFTER_OPENING_DATE")

    gross_interest = (
        principal
        * annual_interest_rate
        * Decimal(days)
        / Decimal("36500")
    ).quantize(CENT, rounding=ROUND_HALF_UP)
    tax_amount = (
        gross_interest * tax_rate / Decimal("100")
    ).quantize(CENT, rounding=ROUND_HALF_UP)
    net_interest = gross_interest - tax_amount

    return {
        "gross_interest": gross_interest,
        "tax_amount": tax_amount,
        "net_interest": net_interest,
        "maturity_amount": principal + net_interest,
    }
