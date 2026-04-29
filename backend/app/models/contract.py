from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

# Controlled vocabularies (enforced at Pydantic layer, stored as plain strings)
LIFECYCLE_STATUSES = ("draft", "review", "approval", "pending_signature", "executed", "expired", "terminated")
JURISDICTIONS = ("IN", "EU", "US", "APAC", "GLOBAL")
CONTRACT_TYPES = ("NDA", "MSA", "SLA", "SOW", "Employment", "Vendor", "Partnership", "Other")
ESIGN_PROVIDERS = ("leegality", "docusign")
ESIGN_STATUSES = ("sent", "viewed", "signed", "declined")


class Contract(Base):
    __tablename__ = "contracts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)

    # ── Basic info ────────────────────────────────────────────────────────────
    title: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_filename: Mapped[str] = mapped_column(String, nullable=False)
    file_path: Mapped[str] = mapped_column(String, nullable=False)
    original_pdf_url: Mapped[str | None] = mapped_column(String, nullable=True)
    file_type: Mapped[str] = mapped_column(String, nullable=False)          # pdf | docx
    file_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    contract_type: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    department: Mapped[str | None] = mapped_column(String, nullable=True)

    # ── Jurisdiction & data residency ─────────────────────────────────────────
    jurisdiction: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    governing_law: Mapped[str | None] = mapped_column(String, nullable=True)
    data_region: Mapped[str | None] = mapped_column(String, nullable=True)
    counterparty_region: Mapped[str | None] = mapped_column(String, nullable=True)

    # ── Counterparty ──────────────────────────────────────────────────────────
    counterparty_name: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    counterparty_email: Mapped[str | None] = mapped_column(String, nullable=True)

    # ── Lifecycle ─────────────────────────────────────────────────────────────
    lifecycle_status: Mapped[str] = mapped_column(String, default="draft", nullable=False, index=True)

    # ── Key dates ─────────────────────────────────────────────────────────────
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)

    # ── eSign ─────────────────────────────────────────────────────────────────
    esign_provider: Mapped[str | None] = mapped_column(String, nullable=True)
    esign_envelope_id: Mapped[str | None] = mapped_column(String, nullable=True)
    esign_status: Mapped[str | None] = mapped_column(String, nullable=True)

    # ── Ownership ─────────────────────────────────────────────────────────────
    owner_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    template_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("contract_templates.id", ondelete="SET NULL"), nullable=True
    )

    # ── Timestamps ────────────────────────────────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, onupdate=func.now(), nullable=True)

    def __repr__(self) -> str:
        return f"<Contract id={self.id} title={self.title!r} status={self.lifecycle_status!r}>"
