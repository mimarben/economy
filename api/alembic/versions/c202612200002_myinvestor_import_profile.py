"""Add a MyInvestor Cuenta Remunerada CSV import profile.

Revision ID: c202612200002
Revises: c202612200001
Create Date: 2026-12-20
"""
import json
from typing import Sequence, Union

from alembic import op


revision: str = "c202612200002"
down_revision: Union[str, Sequence[str], None] = "c202612200001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


MYINVESTOR_COLUMNS = {
    "date": ["Fecha de operación"],
    "date_format": ["M/d/yyyy"],
    "description": ["Concepto"],
    "amount": ["Importe"],
    "currency": ["Divisa"],
    "reconcile_balance": ["false"],
}


def upgrade() -> None:
    columns = json.dumps(MYINVESTOR_COLUMNS, ensure_ascii=False)
    op.execute(f"""
        WITH myinvestor_origin AS (
            INSERT INTO import_origins (code, name, active, created_at, updated_at)
            VALUES ('MYINVESTOR', 'MyInvestor', true, now(), now())
            ON CONFLICT (code) DO UPDATE
            SET name = EXCLUDED.name, active = true, deleted_at = NULL, updated_at = now()
            RETURNING id
        )
        INSERT INTO import_profiles (
            origin_id, name, header_row_guess, columns, active, version,
            file_type, created_at, updated_at
        )
        SELECT
            id, 'MyInvestor Cuenta Remunerada CSV', 1, '{columns}'::jsonb,
            true, 1, 'csv', now(), now()
        FROM myinvestor_origin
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
        DELETE FROM import_profiles
        WHERE name = 'MyInvestor Cuenta Remunerada CSV'
          AND origin_id = (SELECT id FROM import_origins WHERE code = 'MYINVESTOR')
    """)
    op.execute("""
        DELETE FROM import_origins
        WHERE code = 'MYINVESTOR'
    """)
