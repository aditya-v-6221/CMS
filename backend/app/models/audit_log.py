from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AuditLog(Base):
    """
    Append-only record of every significant action in the system.
    Never update or delete rows — this is the source of truth for the audit trail.
    """
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)

    # What was touched
    entity_type: Mapped[str] = mapped_column(String, nullable=False, index=True)  # contract | user | template | token
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # What happened
    action: Mapped[str] = mapped_column(String, nullable=False, index=True)
    # e.g. created | updated | deleted | lifecycle_transition | reviewer_assigned |
    #       approver_assigned | comment_added | esign_sent | esign_signed | token_created

    # Who did it (null = system / webhook)
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Before / after (JSON strings, nullable)
    previous_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Request context
    ip_address: Mapped[str | None] = mapped_column(String, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False, index=True)

    def __repr__(self) -> str:
        return f"<AuditLog id={self.id} action={self.action!r} entity={self.entity_type}:{self.entity_id}>"
