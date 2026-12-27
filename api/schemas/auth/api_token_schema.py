from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field, field_validator


class ApiTokenCreate(BaseModel):
    """Request body for creating a new API token."""

    name: str = Field(
        ..., min_length=1, max_length=100,
        description="Descriptive name (e.g. 'brain-sync')",
    )
    scopes: list[str] = Field(
        default=["read"],
        description="Permission scopes: 'read' and/or 'write'",
    )
    expires_in_days: int | None = Field(
        default=90, ge=1,
        description=(
            "Days until the token expires. "
            "Null means never expires (not recommended)."
        ),
    )

    @field_validator("scopes")
    @classmethod
    def _valid_scopes(cls, v: list[str]) -> list[str]:
        allowed = {"read", "write"}
        for scope in v:
            if scope not in allowed:
                raise ValueError(
                    f"Scope '{scope}' is not valid. Allowed: {', '.join(sorted(allowed))}"
                )
        return v


class ApiTokenCreated(BaseModel):
    """Response returned after creating a token — includes the raw token ONCE."""

    id: int
    name: str
    prefix: str
    scopes: list[str]
    expires_at: datetime | None
    token: str
    created_at: datetime


class ApiTokenSummary(BaseModel):
    """Token representation for listing — NEVER exposes the hash or raw value."""

    id: int
    name: str
    prefix: str
    scopes: list[str]
    expires_at: datetime | None
    revoked_at: datetime | None
    last_used_at: datetime | None
    created_at: datetime
    status: str  # "active" | "expired" | "revoked"