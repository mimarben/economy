"""Add a PayPal CSV import profile and mark ING PayPal charges discardable.

Revision ID: c202612040005
Revises: c202612040004
Create Date: 2026-12-04
"""
import json
from typing import Sequence, Union

from alembic import op


revision: str = "c202612040005"
down_revision: Union[str, Sequence[str], None] = "c202612040004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PAYPAL_COLUMNS = {
    "date": ["Fecha"],
    "description": ["Nombre"],
    "description_fallback": ["Tipo"],
    "amount": ["Total"],
    "balance": ["Saldo"],
    "currency": ["Divisa"],
    "status": ["Estado"],
    "transaction_type": ["Tipo"],
    "allowed_statuses": ["Completado"],
    "reconcile_balance": ["false"],
    "discard_types": [
        "Autorización general",
        "Depósito bancario en cuenta PayPal",
        "Retirada iniciada por el usuario",
        "Conversión de divisas general",
        "Cancelación",
        "Desprovisto de autorización",
    ],
}


def upgrade() -> None:
    ing_extra = json.dumps({
        "discard_negative_descriptions": ["paypal"],
    })
    paypal_columns = json.dumps(PAYPAL_COLUMNS, ensure_ascii=False)
    op.execute(f"""
        UPDATE import_profiles
        SET columns = columns || '{ing_extra}'::jsonb
        WHERE name = 'ING Excel Account'
    """)
    op.execute(f"""
        WITH paypal_origin AS (
        INSERT INTO import_origins (code, name, active, created_at, updated_at)
        VALUES ('PAYPAL', 'PayPal', true, now(), now())
        ON CONFLICT (code) DO UPDATE
        SET name = EXCLUDED.name, active = true, deleted_at = NULL, updated_at = now()
        RETURNING id
        )
        INSERT INTO import_profiles (
            origin_id, name, header_row_guess, columns, active, version,
            file_type, created_at, updated_at
        )
        SELECT
            id, 'PayPal CSV', 1, '{paypal_columns}'::jsonb, true, 1,
            'csv', now(), now()
        FROM paypal_origin
        ON CONFLICT (origin_id, name) DO UPDATE
        SET header_row_guess = EXCLUDED.header_row_guess,
            columns = EXCLUDED.columns,
            active = true,
            version = EXCLUDED.version,
            file_type = EXCLUDED.file_type,
            deleted_at = NULL,
            updated_at = now()
    """)


def downgrade() -> None:
    op.execute("""
        UPDATE import_profiles
        SET columns = columns - 'discard_negative_descriptions',
            updated_at = now()
        WHERE name = 'ING Excel Account'
    """)
    op.execute("""
        DELETE FROM import_profiles
        WHERE name = 'PayPal CSV'
          AND origin_id = (SELECT id FROM import_origins WHERE code = 'PAYPAL')
    """)
    op.execute("""
        DELETE FROM import_origins
        WHERE code = 'PAYPAL'
    """)
