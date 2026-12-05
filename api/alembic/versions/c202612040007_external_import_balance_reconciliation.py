"""Disable bank balance reconciliation for external wallet import profiles.

Revision ID: c202612040007
Revises: c202612040006
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op


revision: str = "c202612040007"
down_revision: Union[str, Sequence[str], None] = "c202612040006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        UPDATE import_profiles
        SET columns = columns || '{"reconcile_balance": ["false"]}'::jsonb,
            updated_at = now()
        WHERE deleted_at IS NULL
          AND (
              lower(name) LIKE '%paypal%'
              OR lower(name) LIKE '%revolut%'
          )
    """)


def downgrade() -> None:
    op.execute("""
        UPDATE import_profiles
        SET columns = columns - 'reconcile_balance',
            updated_at = now()
        WHERE deleted_at IS NULL
          AND (
              lower(name) LIKE '%paypal%'
              OR lower(name) LIKE '%revolut%'
          )
    """)
