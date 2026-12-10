#!/usr/bin/env python3
"""One-off, idempotent correction of Cartera Red's investment data.

Fixes the four defects documented in docs/audits/INVERSIONES_DIAGNOSTICO.md:

  H1  duplicate Europe transfer: soft-delete log 123, keep 120
  H2  NAV-valued openings: restore 98/100/101, soft-delete 105/107/108
  H3  Emerging transfer: recompute units at the latest known NAV (256.00)
  H4  Emerging quote: correct 25.60 back to 256.00

The script validates the expected current state before changing anything,
prints a dry-run diff, simulates the resulting totals through PositionService
and only writes with --apply. Running it twice is a no-op.

Usage (from api/):
    python scripts/correct_cartera_red.py            # dry-run
    python scripts/correct_cartera_red.py --apply    # write
"""
import argparse
import json
import sys
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

# Allow `python scripts/correct_cartera_red.py` from api/
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from db.database import SessionFactory  # noqa: E402
from models import InvestmentLog, MarketQuote  # noqa: E402
from services.investments.position_service import PositionService  # noqa: E402
from services.logs.logger_service import setup_logger  # noqa: E402

logger = setup_logger("correct_cartera_red")

CARTERA_RED_ID = 23
EMERGING_INSTRUMENT_ID = 17
EMERGING_QUOTE_ID = 15
DEFAULT_NAV = Decimal("256.00")
EXPECTED_CASH_IN = Decimal("73040.27")
EXPECTED_VALUE = Decimal("79256.13")
TOLERANCE = Decimal("0.05")

# (active log, investment id, units, reported cost, opening reference)
# The original 98/100/101 rows stay soft-deleted: 98 and 100 have no
# investment_instrument_id, so restoring them would break the leg valuation.
OPENING_PAIRS = (
    (105, 32, Decimal("7.31000000"), Decimal("2872.99"), "portfolio-opening:4"),
    (107, 34, Decimal("70.86000000"), Decimal("2385.53"), "portfolio-opening:6"),
    (108, 35, Decimal("125.08000000"), Decimal("2436.30"), "portfolio-opening:7"),
)


def _d(value) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _same(left, right, tolerance: Decimal = Decimal("0.000001")) -> bool:
    left, right = _d(left), _d(right)
    return left is not None and right is not None and abs(left - right) <= tolerance


def _money(value) -> str:
    return f"{_d(value):.2f} €" if value is not None else "—"


def _snapshot(log: InvestmentLog) -> dict:
    return {
        "id": log.id,
        "investment_id": log.investment_id,
        "date": log.date.isoformat() if log.date else None,
        "action": log.action.value if hasattr(log.action, "value") else str(log.action),
        "quantity": str(log.quantity) if log.quantity is not None else None,
        "price_per_unit": str(log.price_per_unit) if log.price_per_unit is not None else None,
        "invested_amount": str(log.invested_amount) if log.invested_amount is not None else None,
        "external_ref": log.external_ref,
        "note": log.note,
        "deleted_at": log.deleted_at.isoformat() if log.deleted_at else None,
    }


def _plan(changes: list, already: list, fix: str, table: str, row_id: int,
          action: str, before: dict, after: dict) -> None:
    changes.append({
        "fix": fix,
        "table": table,
        "id": row_id,
        "action": action,
        "before": before,
        "after": after,
    })


def _already(already: list, fix: str, table: str, row_id: int, state: str) -> None:
    already.append({"fix": fix, "table": table, "id": row_id, "state": state})


def _validate_and_plan(logs: dict[int, InvestmentLog], quote: MarketQuote | None,
                       nav: Decimal, now: datetime) -> tuple[list, list]:
    changes: list = []
    already: list = []

    # ---- H1: duplicate Europe BUY -------------------------------------
    keep, drop = logs.get(120), logs.get(123)
    if keep is None or drop is None:
        raise ValueError("H1: logs 120/123 not found")
    if not (
        keep.investment_id == drop.investment_id == 30
        and _same(keep.quantity, drop.quantity)
        and _same(keep.price_per_unit, drop.price_per_unit)
        and _same(keep.invested_amount, drop.invested_amount)
    ):
        raise ValueError("H1: logs 120 and 123 are not identical; aborting")
    if drop.deleted_at is None:
        _plan(changes, already, "H1", "investments_logs", 123,
              "soft-delete duplicate", _snapshot(drop),
              {"deleted_at": now.isoformat()})
    elif keep.deleted_at is None:
        _already(already, "H1", "investments_logs", 123, "already soft-deleted")
    else:
        raise ValueError("H1: both 120 and 123 are deleted; aborting")

    # ---- H2: openings at reported cost --------------------------------
    for nav_id, investment_id, units, cost, opening_ref in OPENING_PAIRS:
        nav_log = logs.get(nav_id)
        if nav_log is None:
            raise ValueError(f"H2: log {nav_id} not found")
        if not (nav_log.investment_id == investment_id and _same(nav_log.quantity, units)):
            raise ValueError(f"H2: unexpected values in log {nav_id}; aborting")
        expected_price = (cost / units).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
        if nav_log.deleted_at is None:
            if _same(nav_log.invested_amount, cost) and _same(nav_log.price_per_unit, expected_price):
                _already(already, "H2", "investments_logs", nav_id,
                         "opening already at reported cost")
            else:
                _plan(changes, already, "H2", "investments_logs", nav_id,
                      "set reported cost", _snapshot(nav_log),
                      {
                          "price_per_unit": str(expected_price),
                          "invested_amount": str(cost),
                          "external_ref": opening_ref,
                          "note": "Saldo inicial consolidado · corrección: coste reportado",
                      })
        else:
            raise ValueError(f"H2: log {nav_id} is deleted; aborting")

    # ---- H3: Emerging transfer units ----------------------------------
    transfer = logs.get(126)
    if transfer is None or transfer.investment_id != 31:
        raise ValueError("H3: log 126 not found in investment 31")
    amount = _d(transfer.invested_amount)
    if amount is None or amount <= 0:
        raise ValueError("H3: log 126 has no invested amount; aborting")
    expected_units = (amount / nav).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
    if _same(transfer.price_per_unit, Decimal("51.39")) and _same(transfer.quantity, Decimal("98.76629694")):
        note = transfer.note or "traspaso de Fondo 75/25"
        _plan(changes, already, "H3", "investments_logs", 126,
              "recompute units at destination NAV", _snapshot(transfer),
              {
                  "quantity": str(expected_units),
                  "price_per_unit": str(nav),
                  "note": f"{note} · corrección: unidades a NAV {nav} (2026-12-04)",
              })
    elif _same(transfer.price_per_unit, nav) and _same(transfer.quantity, expected_units):
        _already(already, "H3", "investments_logs", 126, "units already at destination NAV")
    else:
        raise ValueError(
            f"H3: unexpected transfer values (qty={transfer.quantity}, "
            f"price={transfer.price_per_unit}); aborting"
        )

    # ---- H4: Emerging quote scale -------------------------------------
    if quote is None or quote.instrument_id != EMERGING_INSTRUMENT_ID:
        raise ValueError("H4: quote for instrument 17 not found")
    if _same(quote.last_price, Decimal("25.60")):
        _plan(changes, already, "H4", "market_quotes", quote.id,
              "restore quote scale", {
                  "last_price": str(quote.last_price),
                  "previous_close": str(quote.previous_close),
              }, {
                  "last_price": str(nav),
                  "previous_close": "252.83",
              })
    elif _same(quote.last_price, nav):
        if quote.previous_close is not None and _same(quote.previous_close, Decimal("25.283")):
            _plan(changes, already, "H4", "market_quotes", quote.id,
                  "restore previous close scale", {
                      "previous_close": str(quote.previous_close),
                  }, {
                      "previous_close": "252.83",
                  })
        else:
            _already(already, "H4", "market_quotes", quote.id, "quote already at destination NAV")
    else:
        raise ValueError(f"H4: unexpected quote price {quote.last_price}; aborting")

    return changes, already


def _apply_changes(logs: dict[int, InvestmentLog], quote: MarketQuote,
                   nav: Decimal, now: datetime) -> None:
    # H1
    logs[123].deleted_at = now
    logs[123].updated_at = now

    # H2
    for nav_id, _, units, cost, opening_ref in OPENING_PAIRS:
        log = logs[nav_id]
        log.price_per_unit = (cost / units).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
        log.invested_amount = cost
        log.external_ref = opening_ref
        log.note = "Saldo inicial consolidado · corrección: coste reportado"
        log.updated_at = now

    # H3
    transfer = logs[126]
    amount = _d(transfer.invested_amount)
    transfer.quantity = (amount / nav).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
    transfer.price_per_unit = nav
    note = transfer.note or "traspaso de Fondo 75/25"
    if "corrección: unidades a NAV" not in note:
        transfer.note = f"{note} · corrección: unidades a NAV {nav} (2026-12-04)"
    transfer.updated_at = now

    # H4
    quote.last_price = nav
    quote.previous_close = Decimal("252.83")
    quote.updated_at = now


def _cartera_red(db) -> tuple:
    result = PositionService(db).list_positions()
    group = next(p for p in result.positions if p.investment_id == CARTERA_RED_ID)
    return group


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true",
                        help="write the changes (default: dry-run)")
    parser.add_argument("--nav", type=Decimal, default=DEFAULT_NAV,
                        help=f"destination NAV for the Emerging transfer (default: {DEFAULT_NAV})")
    args = parser.parse_args()

    now = datetime.utcnow()
    db = SessionFactory()
    try:
        logs = {
            log.id: log
            for log in db.query(InvestmentLog)
            .filter(InvestmentLog.id.in_([98, 100, 101, 105, 107, 108, 120, 123, 126]))
            .all()
        }
        quote = db.query(MarketQuote).filter(MarketQuote.id == EMERGING_QUOTE_ID).one_or_none()

        before = _cartera_red(db)
        changes, already = _validate_and_plan(logs, quote, args.nav, now)

        print("=" * 78)
        print(f"Cartera Red — corrección de datos ({'APPLY' if args.apply else 'DRY-RUN'})")
        print("=" * 78)
        print(f"Antes:  aportado {_money(before.cash_in)} · valor {_money(before.value)} "
              f"· P/L {_money(before.unrealized_pl)} ({before.pl_pct} %)")
        print(f"Cambios planificados: {len(changes)} · ya aplicados: {len(already)}")

        for change in changes:
            print(f"  [{change['fix']}] {change['table']}#{change['id']} "
                  f"{change['action']}: {json.dumps(change['before'], ensure_ascii=False)} "
                  f"-> {json.dumps(change['after'], ensure_ascii=False)}")
        for item in already:
            print(f"  [{item['fix']}] {item['table']}#{item['id']}: {item['state']}")

        if changes:
            _apply_changes(logs, quote, args.nav, now)
            db.flush()

        after = _cartera_red(db)
        print("-" * 78)
        print(f"Después: aportado {_money(after.cash_in)} · valor {_money(after.value)} "
              f"· P/L {_money(after.unrealized_pl)} ({after.pl_pct} %)")

        ok = (
            abs(_d(after.cash_in) - EXPECTED_CASH_IN) <= TOLERANCE
            and abs(_d(after.value) - EXPECTED_VALUE) <= TOLERANCE
        )
        if not ok:
            print(f"ERROR: los totales no coinciden con lo esperado "
                  f"({_money(EXPECTED_CASH_IN)} / {_money(EXPECTED_VALUE)}).")
            db.rollback()
            return 1

        if args.apply:
            db.commit()
            print("Cambios confirmados (COMMIT).")
        else:
            db.rollback()
            print("Dry-run: no se ha escrito nada. Usa --apply para confirmar.")
        print("=" * 78)
        return 0
    except Exception as exc:
        db.rollback()
        logger.error("Corrección abortada: %s", exc)
        print(f"ERROR: {exc}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
