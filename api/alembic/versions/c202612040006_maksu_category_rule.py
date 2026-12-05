"""Include MAKSU variants in the Coche category rule.

Revision ID: c202612040006
Revises: c202612040005
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op


revision: str = "c202612040006"
down_revision: Union[str, Sequence[str], None] = "c202612040005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        UPDATE category_rules
        SET pattern = CASE
            WHEN position('MAKSU' in pattern) > 0 THEN pattern
            ELSE pattern || '|' || chr(92) || 'b(MAKSU|MASKU)' || chr(92) || 'b'
        END,
            deleted_at = NULL,
            is_active = true,
            updated_at = now()
        WHERE type = 'EXPENSE'
          AND (
              id = 75
              OR name = 'Garaje y aparcamiento'
          )
    """)


def downgrade() -> None:
    op.execute("""
        UPDATE category_rules
        SET pattern = 'GARAJE|ALQUILER.*GARAJE|PARKING',
            updated_at = now()
        WHERE type = 'EXPENSE'
          AND name = 'Garaje y aparcamiento'
          AND deleted_at IS NULL
    """)
