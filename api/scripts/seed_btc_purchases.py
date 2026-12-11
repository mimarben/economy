"""
Script para poblar las compras de BTC desde Criptan.

Ejecutar: python -m api.scripts.seed_btc_purchases

Datos extraídos de la tabla compartida por el usuario.
"""
import sys
import os
from datetime import date
from decimal import Decimal

# Añadir el directorio api al path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from db.database import SessionFactory, atomic
from models import Investment, InvestmentLog, Instrument
from models.core.enums import ActionEnum as ActionEnumType, CurrencyEnum
from models.investments.investment_log_model import LogOriginEnum
from services.core.dedup_service import generate_dedup_hash


# Configuración — ¡AJUSTAR SEGÚN TU BD!
ACCOUNT_ID = 20          # Criptan: BTC
CATEGORY_ID = 5          # Cripto
INSTRUMENT_ID = 25       # Bitcoin (ISIN=BTC, CRYPTO, EUR)
CURRENCY = CurrencyEnum.EUR

# Total de BTC acumulado (incluyendo intereses)
TOTAL_BTC = Decimal("0.30329060")
# IMPORTE NETO (columna de tu tabla, sin comisión) de la primera compra = amount del investment
PRIMERA_COMPRA_EUR = Decimal("100.00")
TOTAL_COMPRAS_EUR = Decimal("22473.10")  # suma de todos los invested_amount (netos, sin comisión)

# Movimientos de compra (fecha, invertido_EUR, BTC_comprados)
COMPRAS = [
    (date(2024, 11, 7),   Decimal("100.00"),    Decimal("0.00139732")),
    (date(2024, 11, 25),  Decimal("2000.00"),   Decimal("0.022363332")),
    (date(2024, 12, 4),   Decimal("200.00"),    Decimal("0.00215360")),
    (date(2025, 1, 2),    Decimal("200.00"),    Decimal("0.00210412")),
    (date(2025, 2, 3),    Decimal("250.00"),    Decimal("0.00266591")),
    (date(2025, 3, 3),    Decimal("250.00"),    Decimal("0.00289233")),
    (date(2025, 3, 28),   Decimal("2500.00"),   Decimal("0.03122299")),
    (date(2025, 5, 2),    Decimal("966.02"),    Decimal("0.00978086")),
    (date(2025, 7, 2),    Decimal("34.46"),     Decimal("0.00032231")),
    (date(2025, 7, 8),    Decimal("3010.00"),   Decimal("0.03226434")),
    (date(2025, 11, 21),  Decimal("1000.00"),   Decimal("0.01369957")),
    (date(2025, 11, 24),  Decimal("1000.00"),   Decimal("0.01326220")),
    (date(2026, 1, 26),   Decimal("3550.00"),   Decimal("0.047316066")),
    (date(2026, 1, 31),   Decimal("1761.64"),   Decimal("0.024643844")),
    (date(2026, 2, 18),   Decimal("1500.00"),   Decimal("0.02609785")),
    (date(2026, 2, 20),   Decimal("150.98"),    Decimal("0.00258071")),
    (date(2026, 5, 2),    Decimal("4000.00"),   Decimal("0.065188363")),
]


def main():
    db = SessionFactory()
    
    try:
        with atomic(db):
            # 1. Eliminar investment y logs existentes
            existing = db.query(Investment).filter(
                Investment.account_id == ACCOUNT_ID,
                Investment.deleted_at.is_(None),
            ).all()
            
            for inv in existing:
                print(f"  Eliminando investment id={inv.id} desc=\"{inv.description}\"")
                # Hard-delete logs
                db.query(InvestmentLog).filter(
                    InvestmentLog.investment_id == inv.id
                ).delete()
                # Soft-delete investment
                inv.deleted_at = date.today()
            
            db.flush()
            
            # 2. Verificar instrumento
            instrument = db.query(Instrument).filter(Instrument.id == INSTRUMENT_ID).first()
            if not instrument:
                print(f"ERROR: Instrumento id={INSTRUMENT_ID} no encontrado")
                return
            print(f"Instrumento: {instrument.name} (id={instrument.id}, asset_class={instrument.asset_class})")
            
            # 3. Crear investment principal
            desc = "CT:BTC"
            dedup = generate_dedup_hash(
                ACCOUNT_ID, date.today().isoformat(), PRIMERA_COMPRA_EUR, desc
            )
            inv = Investment(
                description=desc,
                date=COMPRAS[0][0],  # fecha de la primera compra
                currency="EUR",
                amount=PRIMERA_COMPRA_EUR,
                dedup_hash=dedup,
                isin="BTC",
                account_id=ACCOUNT_ID,
                category_id=CATEGORY_ID,
                instrument_id=INSTRUMENT_ID,
            )
            db.add(inv)
            db.flush()
            print(f"\nInvestment creado: id={inv.id} desc=\"{desc}\" amount={PRIMERA_COMPRA_EUR}€ isin=BTC")
            
            # 4. Insertar compras como InvestmentLogs
            # NOTA: La primera compra ya está incluida en investment.amount,
            # así que su log lleva invested_amount=None para no duplicar.
            total_btc_logged = Decimal("0")
            total_eur_logged = Decimal("0")
            
            for i, (compra_fecha, compra_eur, compra_btc) in enumerate(COMPRAS):
                precio = (compra_eur / compra_btc).quantize(Decimal("0.01"))
                total_btc_logged += compra_btc
                # La primera compra no suma al total para evitar duplicar amount
                if i > 0:
                    total_eur_logged += compra_eur
                
                log = InvestmentLog(
                    investment_id=inv.id,
                    source_account_id=inv.account_id,
                    date=compra_fecha,
                    action="BUY",
                    quantity=compra_btc,
                    price_per_unit=precio,
                    current_value=compra_eur,
                    # La primera compra ya está en investment.amount
                    invested_amount=compra_eur if i > 0 else None,
                    origin="manual",
                    currency="EUR",
                    note=f"Compra BTC Criptan: {compra_btc} BTC a {precio}€",
                )
                db.add(log)
            
            # 5. Log HOLD final con el saldo actual (incluye intereses)
            hold_log = InvestmentLog(
                investment_id=inv.id,
                source_account_id=inv.account_id,
                date=date.today(),
                action="HOLD",
                quantity=TOTAL_BTC,
                current_value=None,  # se rellenará con precio de mercado
                invested_amount=None,
                origin="manual",
                currency="EUR",
                note=f"Saldo actual: {TOTAL_BTC} BTC (incluye intereses)",
            )
            db.add(hold_log)
            
            db.flush()
            
            print(f"\n=== RESUMEN ===")
            print(f"Compras insertadas: {len(COMPRAS)}")
            total_sistema = PRIMERA_COMPRA_EUR + total_eur_logged
            print(f"Total EUR invertido (amount + logs): {PRIMERA_COMPRA_EUR} + {total_eur_logged:.2f} = {total_sistema:.2f}€")
            print(f"Total BTC comprado (logs): {total_btc_logged}")
            print(f"Saldo actual (incluye intereses): {TOTAL_BTC} BTC")
            print(f"Diferencia (intereses): {TOTAL_BTC - total_btc_logged} BTC")
            
    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        raise
    finally:
        db.close()
    
    print("\n✅ Script completado. Ve al dashboard y pulsa 'Actualizar'.")


if __name__ == "__main__":
    main()