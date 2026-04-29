from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ExternalAccessToken(Base):
    """
    Time-limited, single-purpose token sent to counterparties for
    no-auth contract viewing or signing. Never issues a JWT.
    """
    __tablename__ = "external_access_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    contract_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("contracts.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # secrets.token_urlsafe(32) — unique, indexed for O(1) lookup
    token: Mapped[str] = mapped_column(String, unique=True, index=True, nullable=False)

    email: Mapped[str] = mapped_column(String, nullable=False)       # counterparty email
    access_type: Mapped[str] = mapped_column(String, nullable=False)  # view | sign

    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<ExternalAccessToken id={self.id} email={self.email!r} type={self.access_type!r}>"
