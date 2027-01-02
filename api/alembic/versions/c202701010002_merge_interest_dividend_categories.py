"""Merge income interest and dividend categories.

Revision ID: c202701010002
Revises: c202701010001
Create Date: 2027-01-01
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "c202701010002"
down_revision: Union[str, Sequence[str], None] = "c202701010001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_CATEGORY_NAMES = (
    "interes",
    "interés",
    "intereses",
    "interest",
    "interests",
    "dividendo",
    "dividendos",
    "dividend",
    "dividends",
    "intereses/dividendos",
    "interés/dividendos",
)
_INTEREST_NAMES = {"interes", "interés", "intereses", "interest", "interests"}
_COMBINED_NAMES = {"intereses/dividendos", "interés/dividendos"}


def upgrade() -> None:
    connection = op.get_bind()
    name_params = {f"name_{index}": name for index, name in enumerate(_CATEGORY_NAMES)}
    name_placeholders = ", ".join(f":name_{index}" for index in range(len(_CATEGORY_NAMES)))
    categories = connection.execute(
        sa.text(
            f"""
            SELECT id, lower(trim(name)) AS normalized_name
            FROM incomes_categories
            WHERE lower(trim(name)) IN ({name_placeholders})
              AND deleted_at IS NULL
            """
        ),
        name_params,
    ).mappings().all()
    if not categories:
        return

    def canonical_priority(category):
        name = category["normalized_name"]
        if name in _COMBINED_NAMES:
            return 0
        if name in _INTEREST_NAMES:
            return 1
        return 2

    canonical = min(categories, key=canonical_priority)
    canonical_id = canonical["id"]
    duplicate_ids = [
        category["id"] for category in categories if category["id"] != canonical_id
    ]

    if duplicate_ids:
        ids = sa.bindparam("duplicate_ids", expanding=True)
        connection.execute(
            sa.text(
                "UPDATE incomes SET category_id = :canonical_id "
                "WHERE category_id IN :duplicate_ids"
            ).bindparams(ids),
            {"canonical_id": canonical_id, "duplicate_ids": duplicate_ids},
        )
        connection.execute(
            sa.text(
                "UPDATE category_rules SET category_id = :canonical_id "
                "WHERE type = 'INCOME' AND category_id IN :duplicate_ids"
            ).bindparams(ids),
            {"canonical_id": canonical_id, "duplicate_ids": duplicate_ids},
        )
        connection.execute(
            sa.text(
                "UPDATE incomes_categories "
                "SET active = false, deleted_at = CURRENT_TIMESTAMP "
                "WHERE id IN :duplicate_ids"
            ).bindparams(ids),
            {"duplicate_ids": duplicate_ids},
        )

    connection.execute(
        sa.text(
            """
            UPDATE incomes_categories
            SET name = 'Intereses/Dividendos',
                description = 'Intereses y dividendos de cuentas e inversiones',
                active = true,
                deleted_at = NULL
            WHERE id = :canonical_id
            """
        ),
        {"canonical_id": canonical_id},
    )


def downgrade() -> None:
    # The merged transactions cannot be reliably split back into their old categories.
    pass
