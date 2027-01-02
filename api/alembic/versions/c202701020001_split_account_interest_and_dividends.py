"""Split account interest from investment dividends.

Revision ID: c202701020001
Revises: c202701010002
Create Date: 2027-01-02
"""
from typing import Sequence, Union
import re
import unicodedata

import sqlalchemy as sa
from alembic import op


revision: str = "c202701020001"
down_revision: Union[str, Sequence[str], None] = "c202701010002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_INTEREST_NAMES = {
    "interes",
    "intereses",
    "interest",
    "interests",
    "intereses cuenta",
    "interest account",
    "interes dividendos",
    "intereses dividendos",
}
_DIVIDEND_NAMES = {
    "dividendo",
    "dividendos",
    "dividend",
    "dividends",
    "dividendos inversion",
    "dividends investment",
}
_DIVIDEND_RULE_NAME = "Dividendos de inversión"
_DIVIDEND_RULE_PATTERN = r"\b(dividendos?|dividend)\b"


def _normalize_name(value: str) -> str:
    normalized = unicodedata.normalize("NFD", value)
    without_diacritics = "".join(
        char for char in normalized if not unicodedata.combining(char)
    ).lower()
    return re.sub(r"[^a-z0-9]+", " ", without_diacritics).strip()


def _preferred_category(rows, names: set[str], preferred_names: tuple[str, ...]):
    candidates = [
        row for row in rows
        if _normalize_name(row["name"]) in names
    ]
    if not candidates:
        return None

    priority = {name: index for index, name in enumerate(preferred_names)}
    return min(
        candidates,
        key=lambda row: (
            priority.get(_normalize_name(row["name"]), len(priority)),
            not row["active"],
        ),
    )


def _ensure_category(connection, category, name: str, description: str) -> int:
    if category is None:
        return connection.execute(
            sa.text(
                """
                INSERT INTO incomes_categories (name, description, active)
                VALUES (:name, :description, TRUE)
                RETURNING id
                """
            ),
            {"name": name, "description": description},
        ).scalar_one()

    category_id = category["id"]
    connection.execute(
        sa.text(
            """
            UPDATE incomes_categories
            SET name = :name,
                description = :description,
                active = TRUE,
                deleted_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = :category_id
            """
        ),
        {
            "name": name,
            "description": description,
            "category_id": category_id,
        },
    )
    return category_id


def _move_category_references(connection, source_ids: list[int], target_id: int) -> None:
    source_ids = [category_id for category_id in source_ids if category_id != target_id]
    if not source_ids:
        return

    expanding_ids = sa.bindparam("source_ids", expanding=True)
    for table in ("incomes", "category_rules"):
        connection.execute(
            sa.text(
                f"UPDATE {table} SET category_id = :target_id "
                "WHERE category_id IN :source_ids"
            ).bindparams(expanding_ids),
            {"target_id": target_id, "source_ids": source_ids},
        )


def upgrade() -> None:
    connection = op.get_bind()
    categories = connection.execute(
        sa.text(
            "SELECT id, name, active FROM incomes_categories"
        )
    ).mappings().all()

    interest_category = _preferred_category(
        categories,
        _INTEREST_NAMES,
        (
            "intereses cuenta",
            "intereses dividendos",
            "interes dividendos",
            "intereses",
            "interes",
            "interest account",
            "interest",
            "interests",
        ),
    )
    dividend_category = _preferred_category(
        categories,
        _DIVIDEND_NAMES,
        ("dividendos inversion", "dividendos", "dividendo", "dividends", "dividend"),
    )

    interest_id = _ensure_category(
        connection,
        interest_category,
        "Intereses (cuenta)",
        "Intereses generados por una cuenta, sin producto de inversión",
    )
    dividend_id = _ensure_category(
        connection,
        dividend_category,
        "Dividendos (inversión)",
        "Dividendos generados por un producto de inversión",
    )

    interest_ids = [
        row["id"] for row in categories
        if _normalize_name(row["name"]) in _INTEREST_NAMES
    ]
    dividend_ids = [
        row["id"] for row in categories
        if _normalize_name(row["name"]) in _DIVIDEND_NAMES
    ]

    _move_category_references(connection, dividend_ids, dividend_id)

    if interest_ids:
        expanding_interest_ids = sa.bindparam("interest_ids", expanding=True)
        connection.execute(
            sa.text(
                """
                UPDATE incomes
                SET category_id = :dividend_id
                WHERE category_id IN :interest_ids
                  AND (
                    lower(coalesce(description, '')) LIKE '%dividendo%'
                    OR lower(coalesce(description, '')) LIKE '%dividend%'
                  )
                """
            ).bindparams(expanding_interest_ids),
            {"dividend_id": dividend_id, "interest_ids": interest_ids},
        )

    _move_category_references(connection, interest_ids, interest_id)

    duplicate_ids = [
        category_id
        for category_id in (*interest_ids, *dividend_ids)
        if category_id not in (interest_id, dividend_id)
    ]
    if duplicate_ids:
        connection.execute(
            sa.text(
                """
                UPDATE incomes_categories
                SET active = FALSE,
                    deleted_at = coalesce(deleted_at, CURRENT_TIMESTAMP)
                WHERE id IN :duplicate_ids
                """
            ).bindparams(sa.bindparam("duplicate_ids", expanding=True)),
            {"duplicate_ids": duplicate_ids},
        )

    connection.execute(
        sa.text(
            """
            INSERT INTO category_rules (
                name, pattern, type, priority, is_active, ignore_in_analysis,
                category_id, created_at, updated_at
            )
            SELECT
                :name,
                :pattern,
                'INCOME',
                coalesce((SELECT max(priority) FROM category_rules WHERE type = 'INCOME'), 0) + 1,
                TRUE,
                FALSE,
                :category_id,
                CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            WHERE NOT EXISTS (
                SELECT 1
                FROM category_rules
                WHERE type = 'INCOME'
                  AND category_id = :category_id
                  AND name = :name
                  AND deleted_at IS NULL
              )
            """
        ),
        {
            "name": _DIVIDEND_RULE_NAME,
            "pattern": _DIVIDEND_RULE_PATTERN,
            "category_id": dividend_id,
        },
    )

    connection.execute(
        sa.text(
            """
            UPDATE investments_logs
            SET external_ref = 'import-dividend:' || substr(external_ref, 17)
            WHERE action = 'DIVIDEND'
              AND external_ref LIKE 'import-interest:%'
            """
        )
    )

    predicate = "external_ref LIKE 'import-dividend:%' AND deleted_at IS NULL"
    op.create_index(
        "uq_investment_logs_import_dividend_ref",
        "investments_logs",
        ["external_ref"],
        unique=True,
        postgresql_where=sa.text(predicate),
        sqlite_where=sa.text(predicate),
    )


def downgrade() -> None:
    # The category split and historical reclassification cannot be reversed safely.
    pass
