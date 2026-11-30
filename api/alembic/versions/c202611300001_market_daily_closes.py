"""Store verified daily closes separately from unscoped legacy quotes."""

import sqlalchemy as sa
from alembic import op

revision = "c202611300001"
down_revision = "c202611280002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "market_daily_closes",
        sa.Column("instrument_id", sa.Integer(), sa.ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("listing", sa.String(64), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("quoted_at", sa.DateTime(), nullable=False),
        sa.Column("price", sa.Numeric(18, 10), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("market_daily_closes")
