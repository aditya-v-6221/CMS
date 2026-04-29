from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ContractTemplate(Base):
    __tablename__ = "contract_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    contract_type: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    jurisdiction: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    governing_law: Mapped[str | None] = mapped_column(String, nullable=True)

    # Pre-approved template body (markdown / plain text)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Optional path to a .docx master file
    file_path: Mapped[str | None] = mapped_column(String, nullable=True)

    # JSON array string, e.g. '["NDA","Short-form"]'
    tags: Mapped[str | None] = mapped_column(String, nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, onupdate=func.now(), nullable=True)

    def __repr__(self) -> str:
        return f"<ContractTemplate id={self.id} title={self.title!r}>"
