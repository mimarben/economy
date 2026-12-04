"""Add term deposit lifecycle fields to savings.

Revision ID: c202612040001
Revises: c202612030001
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c202612040001"
down_revision: Union[str, Sequence[str], None] = "c202612030001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "savings",
        sa.Column("is_term_deposit", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("savings", sa.Column("term_months", sa.Integer(), nullable=True))
    op.add_column("savings", sa.Column("maturity_date", sa.Date(), nullable=True))
    op.add_column(
        "savings",
        sa.Column("annual_interest_rate", sa.Numeric(6, 4), server_default="0", nullable=False),
    )
    op.add_column(
        "savings",
        sa.Column("tax_rate", sa.Numeric(6, 4), server_default="19", nullable=False),
    )
    op.add_column("savings", sa.Column("gross_interest", sa.Numeric(12, 2), nullable=True))
    op.add_column("savings", sa.Column("tax_amount", sa.Numeric(12, 2), nullable=True))
    op.add_column("savings", sa.Column("net_interest", sa.Numeric(12, 2), nullable=True))
    op.add_column("savings", sa.Column("maturity_amount", sa.Numeric(12, 2), nullable=True))
    op.add_column(
        "savings",
        sa.Column("status", sa.String(16), server_default="active", nullable=False),
    )
    op.add_column("savings", sa.Column("settled_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    for column in (
        "settled_at",
        "status",
        "maturity_amount",
        "net_interest",
        "tax_amount",
        "gross_interest",
        "tax_rate",
        "annual_interest_rate",
        "maturity_date",
        "term_months",
        "is_term_deposit",
    ):
        op.drop_column("savings", column)
