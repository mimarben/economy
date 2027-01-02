"""Support imported investment-interest movements.

Revision ID: c202701010001
Revises: c202612270001
Create Date: 2027-01-01
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "c202701010001"
down_revision: Union[str, Sequence[str], None] = "c202612270001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_IMPORT_REF_PREDICATE = (
    "external_ref LIKE 'import-interest:%' AND deleted_at IS NULL"
)


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TYPE actionenum ADD VALUE IF NOT EXISTS 'INTEREST'")

    op.create_index(
        "uq_investment_logs_import_interest_ref",
        "investments_logs",
        ["external_ref"],
        unique=True,
        postgresql_where=sa.text(_IMPORT_REF_PREDICATE),
        sqlite_where=sa.text(_IMPORT_REF_PREDICATE),
    )
    op.execute(
        sa.text(
            """
            INSERT INTO incomes_categories (name, description, active)
            SELECT 'Intereses', 'Intereses generados por cuentas e inversiones', TRUE
            WHERE NOT EXISTS (
                SELECT 1
                FROM incomes_categories
                WHERE lower(trim(name)) IN ('interes', 'interés', 'intereses', 'interest', 'interests')
            )
            """
        )
    )


def downgrade() -> None:
    op.drop_index(
        "uq_investment_logs_import_interest_ref",
        table_name="investments_logs",
    )
    # Keep the category and PostgreSQL enum value: imported records may use them.
