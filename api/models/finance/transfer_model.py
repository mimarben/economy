from sqlalchemy import Column, Integer, String, Numeric, Date, ForeignKey
from sqlalchemy.orm import relationship

from ..core.base import Base, TimestampMixin


class Transfer(TimestampMixin, Base):
    """A money transfer between two accounts belonging to the same user(s).

    Each transfer records money moving from one account to another.
    The balance of both accounts is updated via ``recalculate``.
    """

    __tablename__ = "transfers"

    id = Column(Integer, primary_key=True, nullable=False, autoincrement=True)
    date = Column(Date, nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    description = Column(String, nullable=True)

    # Foreign Keys
    from_account_id = Column(
        Integer, ForeignKey("accounts.id"), nullable=False, index=True,
    )
    to_account_id = Column(
        Integer, ForeignKey("accounts.id"), nullable=False, index=True,
    )

    # Relationships
    from_account = relationship(
        "Account", back_populates="transfers_from", foreign_keys=[from_account_id],
    )
    to_account = relationship(
        "Account", back_populates="transfers_to", foreign_keys=[to_account_id],
    )