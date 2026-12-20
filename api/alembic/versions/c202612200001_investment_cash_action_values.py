"""Add cash actions used when recalculating account balances.

Revision ID: c202612200001
Revises: investment_source_account
Create Date: 2026-12-20
"""
from typing import Sequence, Union

from alembic import op


revision: str = "c202612200001"
down_revision: Union[str, Sequence[str], None] = "investment_source_account"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    op.execute("ALTER TYPE actionenum ADD VALUE IF NOT EXISTS 'DIVIDEND'")
    op.execute("ALTER TYPE actionenum ADD VALUE IF NOT EXISTS 'FEE'")


def downgrade() -> None:
    # PostgreSQL does not support removing enum labels without rebuilding the type.
    pass
		-0.15	34.51	
06/12/2026	Otros gastos	Transferencias	Pago en Revolut**9250*		-60.00	34.66	