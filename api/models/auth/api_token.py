from sqlalchemy import (
    Column, Integer, String, ForeignKey, DateTime, Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from ..core.base import Base, TimestampMixin


class ApiToken(TimestampMixin, Base):
    """Personal Access Token for machine-to-machine API access.

    - ``token_hash`` stores HMAC-SHA256(pepper, raw_token) — never the raw value.
    - ``prefix`` (``pat_`` + first 10 raw chars) identifies the token in lists
      and logs without revealing the secret.
    - ``scopes`` controls which endpoints the token can access (``read`` /
      ``write``).
    """

    __tablename__ = "api_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer, ForeignKey("users.id"), nullable=False, index=True,
    )
    name = Column(String(100), nullable=False)
    prefix = Column(String(16), nullable=False, unique=True, index=True)
    token_hash = Column(String(128), nullable=False, unique=True)
    scopes = Column(JSONB, nullable=False, default=list)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    last_used_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", backref="api_tokens")