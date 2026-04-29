from datetime import datetime

from pydantic import BaseModel


class SignerItem(BaseModel):
    email: str
    name: str


class SendForSignatureRequest(BaseModel):
    signers: list[SignerItem]


class ESignStatusResponse(BaseModel):
    envelope_id: str
    provider: str
    status: str
    mock: bool


class CreateTokenRequest(BaseModel):
    email: str
    access_type: str = "sign"   # "view" | "sign"
    ttl_days: int = 7


class ExternalTokenResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    contract_id: int
    token: str
    email: str
    access_type: str
    expires_at: datetime
    is_active: bool
    created_at: datetime


class ExternalContractView(BaseModel):
    """Minimal contract info exposed to unauthenticated counterparties."""
    id: int
    title: str | None
    contract_type: str | None
    counterparty_name: str | None
    lifecycle_status: str
    effective_date: str | None
    expiry_date: str | None


class WebhookAck(BaseModel):
    accepted: bool
    contract_id: int | None = None
    esign_status: str | None = None
    lifecycle_status: str | None = None
    action: str | None = None
    envelope_id: str | None = None
