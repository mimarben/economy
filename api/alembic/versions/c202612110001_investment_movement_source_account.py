"""Attribute investment cash movements to their funding account.

Revision ID: investment_source_account
Revises: transfer_sides_20261207
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "investment_source_account"
down_revision: Union[str, Sequence[str], None] = "transfer_sides_20261207"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "investments_logs",
        sa.Column("source_account_id", sa.Integer(), nullable=True),
    )
    op.execute(
        """
        UPDATE investments_logs AS movement
        SET source_account_id = investment.account_id
        FROM investments AS investment
        WHERE movement.investment_id = investment.id
        """
    )
    op.alter_column(
        "investments_logs",
        "source_account_id",
        existing_type=sa.Integer(),
        nullable=False,
    )
    op.create_foreign_key(
        "fk_investments_logs_source_account_id",
        "investments_logs",
        "accounts",
        ["source_account_id"],
        ["id"],
    )
    op.create_index(
        "ix_investments_logs_source_account_id",
        "investments_logs",
        ["source_account_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_investments_logs_source_account_id",
        table_name="investments_logs",
    )
    op.drop_constraint(
        "fk_investments_logs_source_account_id",
        "investments_logs",
        type_="foreignkey",
    )
    op.drop_column("investments_logs", "source_account_id")
