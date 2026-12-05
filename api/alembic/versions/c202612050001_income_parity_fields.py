"""Add parity fields to incomes: name, card, personal flag and user.

Revision ID: c202612050001
Revises: c202612040007
Create Date: 2026-12-05
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c202612050001"
down_revision: Union[str, Sequence[str], None] = "c202612040007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("incomes", sa.Column("name", sa.String(), nullable=True))
    op.add_column("incomes", sa.Column("card_id", sa.Integer(), nullable=True))
    op.add_column(
        "incomes",
        sa.Column(
            "is_personal",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )
    op.add_column("incomes", sa.Column("user_id", sa.Integer(), nullable=True))
    op.create_index(op.f("ix_incomes_user_id"), "incomes", ["user_id"], unique=False)
    op.create_foreign_key("fk_incomes_card_id", "incomes", "cards", ["card_id"], ["id"])
    op.create_foreign_key("fk_incomes_user_id", "incomes", "users", ["user_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_incomes_user_id", "incomes", type_="foreignkey")
    op.drop_constraint("fk_incomes_card_id", "incomes", type_="foreignkey")
    op.drop_index(op.f("ix_incomes_user_id"), table_name="incomes")
    op.drop_column("incomes", "user_id")
    op.drop_column("incomes", "is_personal")
    op.drop_column("incomes", "card_id")
    op.drop_column("incomes", "name")
