from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rbac import get_contract_with_access, get_current_user, require_editor_or_above
from app.db import get_db
from app.models.user import User
from app.schemas.contract import ContractResponse
from app.schemas.esign import (
    CreateTokenRequest,
    ESignStatusResponse,
    ExternalContractView,
    ExternalTokenResponse,
    SendForSignatureRequest,
    WebhookAck,
)
from app.services import esign_service, notification_service

router = APIRouter()


# ── Send for signature ────────────────────────────────────────────────────────

@router.post("/{contract_id}/send", response_model=ContractResponse)
def send_for_signature(
    contract_id: int,
    payload: SendForSignatureRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor_or_above),
):
    contract = get_contract_with_access(db, contract_id, current_user)
    signers = [s.model_dump() for s in payload.signers]
    updated = esign_service.send_for_signature(db, contract, signers, current_user.id)

    for signer in payload.signers:
        background_tasks.add_task(
            notification_service.notify_signature_requested,
            to=signer.email,
            contract_title=contract.title or contract.original_filename,
            sign_url=f"{settings.FRONTEND_BASE_URL}/sign/{contract_id}",
        )

    return updated


# ── Status ────────────────────────────────────────────────────────────────────

@router.get("/{contract_id}/status", response_model=ESignStatusResponse)
def esign_status(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    contract = get_contract_with_access(db, contract_id, current_user)
    return esign_service.get_esign_status(db, contract)


# ── External access tokens ────────────────────────────────────────────────────

@router.post("/{contract_id}/tokens", response_model=ExternalTokenResponse, status_code=201)
def create_token(
    contract_id: int,
    payload: CreateTokenRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor_or_above),
):
    contract = get_contract_with_access(db, contract_id, current_user)
    token = esign_service.create_external_token(
        db,
        contract=contract,
        email=payload.email,
        access_type=payload.access_type,
        created_by=current_user.id,
        ttl_days=payload.ttl_days,
    )
    sign_url = f"{settings.FRONTEND_BASE_URL}/external/{token.token}"
    background_tasks.add_task(
        notification_service.notify_signature_requested,
        to=payload.email,
        contract_title=contract.title or contract.original_filename,
        sign_url=sign_url,
    )
    return token


# ── Webhooks ──────────────────────────────────────────────────────────────────

@router.post("/webhook/leegality", response_model=WebhookAck)
async def leegality_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_leegality_signature: str = Header(default=""),
):
    raw = await request.body()
    result = esign_service.process_leegality_webhook(db, raw, x_leegality_signature)
    return WebhookAck(**result)


@router.post("/webhook/docusign", response_model=WebhookAck)
async def docusign_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_docusign_signature: str = Header(default=""),
):
    raw = await request.body()
    result = esign_service.process_docusign_webhook(db, raw, x_docusign_signature)
    return WebhookAck(**result)


# ── External (no-auth) counterparty routes ────────────────────────────────────

@router.get("/external/{token}", response_model=ExternalContractView)
def external_view(token: str, db: Session = Depends(get_db)):
    _, contract = esign_service.validate_external_token(db, token)
    return ExternalContractView(
        id=contract.id,
        title=contract.title,
        contract_type=contract.contract_type,
        counterparty_name=contract.counterparty_name,
        lifecycle_status=contract.lifecycle_status,
        effective_date=str(contract.effective_date) if contract.effective_date else None,
        expiry_date=str(contract.expiry_date) if contract.expiry_date else None,
    )


@router.post("/external/{token}/sign", response_model=WebhookAck)
def external_sign(token: str, db: Session = Depends(get_db)):
    eat, contract = esign_service.validate_external_token(db, token)
    if eat.access_type != "sign":
        raise HTTPException(status_code=403, detail="This token only permits viewing, not signing.")

    from datetime import datetime, timezone
    eat.used_at = datetime.now(timezone.utc)
    eat.is_active = False

    from app.services import audit_service
    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="external_token:used",
        new_value={"token_id": eat.id, "email": eat.email},
    )
    db.commit()

    return WebhookAck(
        accepted=True,
        contract_id=contract.id,
        action="sign_initiated",
        envelope_id=contract.esign_envelope_id,
    )
