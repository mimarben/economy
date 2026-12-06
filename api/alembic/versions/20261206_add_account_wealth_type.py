"""Add explicit wealth semantics to accounts.

Revision ID: wealthaccounttype
Revises: banktransfer
Create Date: 2026-12-06
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "wealthaccounttype"
down_revision: Union[str, Sequence[str], None] = "banktransfer"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    wealth_type = sa.Enum(
        "BANK",
        "INVESTMENT",
        "MIXED",
        name="accountwealthtypeenum",
    )
    wealth_type.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "accounts",
        sa.Column(
            "wealth_type",
            wealth_type,
            nullable=False,
            server_default="BANK",
        ),
    )


def downgrade() -> None:
    op.drop_column("accounts", "wealth_type")
    sa.Enum(name="accountwealthtypeenum").drop(
        op.get_bind(),
        checkfirst=True,
    )
