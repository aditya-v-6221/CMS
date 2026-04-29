import json
from datetime import date, datetime

from pydantic import BaseModel, field_validator

from app.utils.enums import CONTRACT_TYPES, JURISDICTIONS


class TemplateCreate(BaseModel):
    title: str
    description: str | None = None
    contract_type: str | None = None
    jurisdiction: str | None = None
    governing_law: str | None = None
    content: str | None = None
    file_path: str | None = None
    tags: list[str] | None = None

    @field_validator("title")
    @classmethod
    def title_nonempty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("title cannot be blank")
        return v.strip()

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


class TemplateUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    contract_type: str | None = None
    jurisdiction: str | None = None
    governing_law: str | None = None
    content: str | None = None
    file_path: str | None = None
    tags: list[str] | None = None
    is_active: bool | None = None

    @field_validator("title")
    @classmethod
    def title_nonempty(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("title cannot be blank")
        return v.strip() if v else v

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


class TemplateResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    title: str
    description: str | None
    contract_type: str | None
    jurisdiction: str | None
    governing_law: str | None
    content: str | None
    file_path: str | None
    tags: list[str] | None
    is_active: bool
    created_by: int | None
    created_at: datetime
    updated_at: datetime | None

    @field_validator("tags", mode="before")
    @classmethod
    def parse_tags(cls, v) -> list[str] | None:
        if v is None:
            return None
        if isinstance(v, list):
            return v
        try:
            parsed = json.loads(v)
            return parsed if isinstance(parsed, list) else None
        except (json.JSONDecodeError, TypeError):
            return None


class TemplateListResponse(BaseModel):
    items: list[TemplateResponse]
    total: int


class InstantiateTemplateRequest(BaseModel):
    title: str | None = None
    description: str | None = None
    counterparty_name: str | None = None
    counterparty_email: str | None = None
    effective_date: date | None = None
    expiry_date: date | None = None
    department: str | None = None
    jurisdiction: str | None = None
    governing_law: str | None = None
    contract_type: str | None = None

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
