"""Track whether account balances have a trusted reconciliation anchor.

Revision ID: c202612040003
Revises: c202612040002
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c202612040003"
down_revision: Union[str, Sequence[str], None] = "c202612040002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column(
            "balance_reconciled",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("accounts", "balance_reconciled")
