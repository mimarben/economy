"""Track pending sides of imported internal transfers.

Revision ID: transfer_sides_20261207
Revises: wealthaccounttype
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "transfer_sides_20261207"
down_revision: Union[str, Sequence[str], None] = "wealthaccounttype"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "transfer_sides" not in inspector.get_table_names():
        op.create_table(
            "transfer_sides",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("date", sa.Date(), nullable=False),
            sa.Column("amount", sa.Numeric(12, 2), nullable=False),
            sa.Column("description", sa.String(), nullable=True),
            sa.Column("direction", sa.String(3), nullable=False),
            sa.Column("account_id", sa.Integer(), nullable=False),
            sa.Column("counterpart_account_id", sa.Integer(), nullable=True),
            sa.Column("dedup_hash", sa.String(64), nullable=False),
            sa.Column("matched_transfer_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
            sa.ForeignKeyConstraint(["counterpart_account_id"], ["accounts.id"]),
            sa.ForeignKeyConstraint(["matched_transfer_id"], ["transfers.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
    existing_indexes = {index["name"] for index in sa.inspect(bind).get_indexes("transfer_sides")}
    if "ix_transfer_sides_account_id" not in existing_indexes:
        op.create_index("ix_transfer_sides_account_id", "transfer_sides", ["account_id"])
    if "ix_transfer_sides_counterpart_account_id" not in existing_indexes:
        op.create_index("ix_transfer_sides_counterpart_account_id", "transfer_sides", ["counterpart_account_id"])
    if "ix_transfer_sides_matched_transfer_id" not in existing_indexes:
        op.create_index("ix_transfer_sides_matched_transfer_id", "transfer_sides", ["matched_transfer_id"])


def downgrade() -> None:
    op.drop_index("ix_transfer_sides_matched_transfer_id", table_name="transfer_sides")
    op.drop_index("ix_transfer_sides_counterpart_account_id", table_name="transfer_sides")
    op.drop_index("ix_transfer_sides_account_id", table_name="transfer_sides")
    op.drop_table("transfer_sides")
