"""Add auditable account balance history.

Revision ID: c202612040002
Revises: c202612040001
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c202612040002"
down_revision: Union[str, Sequence[str], None] = "c202612040001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("account_balance_logs"):
        op.create_table(
            "account_balance_logs",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("date", sa.Date(), nullable=False),
            sa.Column("balance_before", sa.Numeric(20, 10), nullable=True),
            sa.Column("amount", sa.Numeric(20, 10), nullable=False),
            sa.Column("balance_after", sa.Numeric(20, 10), nullable=False),
            sa.Column("source", sa.String(32), nullable=False),
            sa.Column("reference_id", sa.Integer(), nullable=True),
            sa.Column("note", sa.String(), nullable=True),
            sa.Column("account_id", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
    inspector = sa.inspect(bind)
    existing_indexes = {
        index["name"]
        for index in inspector.get_indexes("account_balance_logs")
    }
    if "ix_account_balance_logs_account_id" not in existing_indexes:
        op.create_index(
            "ix_account_balance_logs_account_id",
            "account_balance_logs",
            ["account_id"],
        )
    op.execute(sa.text("""
        INSERT INTO account_balance_logs
            (date, balance_before, amount, balance_after, source, note, account_id, created_at, updated_at)
        SELECT
            CAST(created_at AS DATE),
            NULL,
            balance,
            balance,
            'opening_balance',
            'Saldo inicial existente',
            id,
            now(),
            now()
        FROM accounts
        WHERE balance IS NOT NULL
          AND deleted_at IS NULL
          AND NOT EXISTS (
              SELECT 1
              FROM account_balance_logs existing
              WHERE existing.account_id = accounts.id
          )
    """))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("account_balance_logs"):
        op.drop_index(
            "ix_account_balance_logs_account_id",
            table_name="account_balance_logs",
        )
        op.drop_table("account_balance_logs")
