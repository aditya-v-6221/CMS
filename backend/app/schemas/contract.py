from datetime import date, datetime

from pydantic import BaseModel, field_validator

from app.utils.enums import CONTRACT_TYPES, JURISDICTIONS, LIFECYCLE_STATUSES


class ContractResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    title: str | None
    description: str | None
    original_filename: str
    file_type: str
    file_size_bytes: int | None
    original_pdf_url: str | None = None
    current_version_id: int | None = None
    contract_type: str | None
    department: str | None
    jurisdiction: str | None
    governing_law: str | None
    data_region: str | None
    counterparty_name: str | None
    counterparty_email: str | None
    lifecycle_status: str
    effective_date: date | None
    expiry_date: date | None
    esign_provider: str | None
    esign_status: str | None
    owner_id: int | None
    reviewed_content: str | None
    template_id: int | None
    created_at: datetime
    updated_at: datetime | None


class ContractUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    contract_type: str | None = None
    department: str | None = None
    jurisdiction: str | None = None
    governing_law: str | None = None
    data_region: str | None = None
    counterparty_name: str | None = None
    counterparty_email: str | None = None
    effective_date: date | None = None
    expiry_date: date | None = None

    @field_validator("jurisdiction")
    @classmethod
    def jurisdiction_valid(cls, v: str | None) -> str | None:
        if v is not None and v not in JURISDICTIONS:
            raise ValueError(f"jurisdiction must be one of {JURISDICTIONS}")
        return v

    @field_validator("contract_type")
    @classmethod
    def type_valid(cls, v: str | None) -> str | None:
        if v is not None and v not in CONTRACT_TYPES:
            raise ValueError(f"contract_type must be one of {CONTRACT_TYPES}")
        return v


class ReviewedContentUpdate(BaseModel):
    reviewed_content: str


class ContractVersionResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: int
    contract_id: int
    version_number: int
    content: str
    status: str
    created_by: int | None
    rendered_pdf_path: str | None = None
    created_at: datetime


class ContractChangeResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: int
    version_id: int
    field_path: str
    original_text: str
    proposed_text: str
    status: str
    created_by: int | None
    created_at: datetime


class ProposeChangeRequest(BaseModel):
    field_path: str
    original_text: str
    proposed_text: str


class ChangeStatusUpdate(BaseModel):
    status: str  # pending | accepted | rejected

    @field_validator("status")
    @classmethod
    def status_valid(cls, v: str) -> str:
        if v not in ("pending", "accepted", "rejected"):
            raise ValueError("status must be pending, accepted, or rejected")
        return v


class GeneratedPdfResponse(BaseModel):
    contract_id: int
    version_id: int
    status: str
    pdf_path: str


class ContractListResponse(BaseModel):
    items: list[ContractResponse]
    total: int


class ReviewerStatusItem(BaseModel):
    model_config = {"from_attributes": True}
    reviewer_id: int
    reviewer_name: str | None = None
    review_order: int
    status: str
    reviewed_at: datetime | None


class ContractStatusResponse(BaseModel):
    id: int
    title: str | None
    lifecycle_status: str
    jurisdiction: str | None
    esign_provider: str | None
    esign_status: str | None
    esign_envelope_id: str | None
    days_until_expiry: int | None
    owner_id: int | None
    reviewers: list[ReviewerStatusItem]
    open_comment_count: int
    total_comment_count: int
