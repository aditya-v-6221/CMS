"""
eSign service — provider routing (Leegality for IN, DocuSign for all others).

Mock mode: when the relevant API key is empty, calls return a synthetic
envelope ID without hitting any external API. This lets the full workflow
run in dev/CI with zero credentials.

HMAC verification is real in both modes — the webhook secret must match.
"""

import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.contract import Contract
from app.models.external_access import ExternalAccessToken
from app.services import audit_service, contract_service
from app.services.jurisdiction_service import get_esign_provider, validate_jurisdiction_rules

logger = logging.getLogger(__name__)

_TOKEN_TTL_DAYS = 7


# ── Internal helpers ──────────────────────────────────────────────────────────

def _mock_envelope_id(provider: str, contract_id: int) -> str:
    return f"mock-{provider}-envelope-{contract_id}-{secrets.token_hex(6)}"


def _leegality_send(contract: Contract, signers: list[dict]) -> str:
    """
    POST to Leegality API. Returns envelope/document ID.
    Falls back to mock if LEEGALITY_API_KEY is not set.
    Uses contract._signing_file (reviewed PDF if available, else original).
    """
    if not settings.LEEGALITY_API_KEY:
        eid = _mock_envelope_id("leegality", contract.id)
        logger.info("[ESIGN mock] Leegality envelope created: %s", eid)
        return eid

    signing_file = getattr(contract, "_signing_file", None)
    files = {}
    if signing_file:
        files = {"file": open(signing_file, "rb")}

    payload = {
        "name": contract.title or contract.original_filename,
        "signers": signers,
    }
    resp = httpx.post(
        f"{settings.LEEGALITY_BASE_URL}/v3/document",
        headers={"Authorization": f"Bearer {settings.LEEGALITY_API_KEY}"},
        data=payload,
        files=files or None,
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()["documentId"]


def _docusign_send(contract: Contract, signers: list[dict]) -> str:
    """
    POST to DocuSign Envelopes API. Returns envelopeId.
    Falls back to mock if DOCUSIGN_INTEGRATION_KEY is not set.
    Uses contract._signing_file (reviewed PDF if available, else original).
    """
    import base64, os

    if not settings.DOCUSIGN_INTEGRATION_KEY:
        eid = _mock_envelope_id("docusign", contract.id)
        logger.info("[ESIGN mock] DocuSign envelope created: %s", eid)
        return eid

    signing_file = getattr(contract, "_signing_file", None)
    documents = []
    if signing_file and os.path.exists(signing_file):
        with open(signing_file, "rb") as f:
            doc_b64 = base64.b64encode(f.read()).decode()
        documents = [{
            "documentBase64": doc_b64,
            "name": contract.title or "Contract",
            "fileExtension": "pdf",
            "documentId": "1",
        }]

    payload = {
        "emailSubject": f"Please sign: {contract.title or contract.original_filename}",
        "documents": documents,
        "recipients": {
            "signers": [
                {"email": s["email"], "name": s["name"], "recipientId": str(i + 1)}
                for i, s in enumerate(signers)
            ]
        },
        "status": "sent",
    }
    resp = httpx.post(
        f"https://demo.docusign.net/restapi/v2.1/accounts/{settings.DOCUSIGN_ACCOUNT_ID}/envelopes",
        headers={
            "Authorization": f"Bearer {settings.DOCUSIGN_INTEGRATION_KEY}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()["envelopeId"]


# ── Public API ────────────────────────────────────────────────────────────────

def send_for_signature(
    db: Session,
    contract: Contract,
    signers: list[dict],   # [{"email": ..., "name": ...}]
    user_id: int,
) -> Contract:
    if contract.lifecycle_status != "pending_signature":
        raise HTTPException(
            status_code=422,
            detail="Contract must be in 'pending_signature' status before sending for eSign.",
        )

    # Fix 1: enforce jurisdiction rules before touching any provider
    validate_jurisdiction_rules(contract)

    # Build the signing file from versioned content (clean PDF, never in-place edits).
    # If versioned review exists, generate final merged PDF; otherwise use original file.
    if contract.current_version_id or contract.reviewed_content:
        from app.services import version_service as _vs
        signing_file = _vs.generate_final_pdf_path(db, contract)
        logger.info("[ESIGN] Sending version-merged PDF for contract %d", contract.id)
    else:
        signing_file = contract_service.resolve_path(contract.file_path)
        logger.info("[ESIGN] Sending original file for contract %d", contract.id)

    # Attach signing_file to contract so provider helpers can include it in real API calls
    contract._signing_file = signing_file

    provider = get_esign_provider(contract)
    try:
        if provider == "leegality":
            envelope_id = _leegality_send(contract, signers)
        else:
            envelope_id = _docusign_send(contract, signers)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"eSign provider error: {exc}") from exc

    contract.esign_provider = provider
    contract.esign_envelope_id = envelope_id
    contract.esign_status = "sent"

    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="esign:sent",
        user_id=user_id,
        new_value={"provider": provider, "envelope_id": envelope_id},
    )
    db.commit()
    db.refresh(contract)
    return contract


def get_esign_status(db: Session, contract: Contract) -> dict:
    """
    Return current eSign status. In mock mode (no API key), returns stored DB value.
    """
    if not contract.esign_envelope_id:
        raise HTTPException(status_code=404, detail="No eSign envelope found for this contract.")

    provider = contract.esign_provider or get_esign_provider(contract)
    is_mock = (
        (provider == "leegality" and not settings.LEEGALITY_API_KEY)
        or (provider == "docusign" and not settings.DOCUSIGN_INTEGRATION_KEY)
    )

    if is_mock:
        return {
            "envelope_id": contract.esign_envelope_id,
            "provider": provider,
            "status": contract.esign_status or "sent",
            "mock": True,
        }

    try:
        if provider == "leegality":
            resp = httpx.get(
                f"{settings.LEEGALITY_BASE_URL}/v3/document/{contract.esign_envelope_id}",
                headers={"Authorization": f"Bearer {settings.LEEGALITY_API_KEY}"},
                timeout=10,
            )
        else:
            resp = httpx.get(
                f"https://demo.docusign.net/restapi/v2.1/accounts/{settings.DOCUSIGN_ACCOUNT_ID}"
                f"/envelopes/{contract.esign_envelope_id}",
                headers={"Authorization": f"Bearer {settings.DOCUSIGN_INTEGRATION_KEY}"},
                timeout=10,
            )
        resp.raise_for_status()
        data = resp.json()
        remote_status = data.get("status") or data.get("esignStatus") or contract.esign_status
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"eSign provider error: {exc}") from exc

    return {
        "envelope_id": contract.esign_envelope_id,
        "provider": provider,
        "status": remote_status,
        "mock": False,
    }


# ── Webhook processing ────────────────────────────────────────────────────────

def _verify_hmac(secret: str, payload: bytes, signature: str) -> None:
    expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=403, detail="Invalid webhook signature.")


def process_leegality_webhook(
    db: Session,
    raw_body: bytes,
    signature: str,
) -> dict:
    """
    Verify HMAC and update contract status from Leegality event.
    Expected payload: {"documentId": "...", "status": "SIGNED" | "DECLINED" | ...}
    """
    _verify_hmac(settings.LEEGALITY_API_KEY or "mock-secret", raw_body, signature)

    import json
    data = json.loads(raw_body)
    envelope_id = data.get("documentId")
    raw_status = (data.get("status") or "").lower()

    status_map = {"signed": "signed", "completed": "signed", "declined": "declined", "viewed": "viewed"}
    esign_status = status_map.get(raw_status, "sent")

    return _apply_webhook(db, envelope_id, esign_status)


def process_docusign_webhook(
    db: Session,
    raw_body: bytes,
    signature: str,
) -> dict:
    """
    Verify HMAC and update contract status from DocuSign Connect event.
    Expected payload: {"envelopeId": "...", "status": "completed" | "declined" | ...}
    """
    _verify_hmac(settings.DOCUSIGN_INTEGRATION_KEY or "mock-secret", raw_body, signature)

    import json
    data = json.loads(raw_body)
    envelope_id = data.get("envelopeId")
    raw_status = (data.get("status") or "").lower()

    status_map = {"completed": "signed", "signed": "signed", "declined": "declined", "delivered": "viewed"}
    esign_status = status_map.get(raw_status, "sent")

    return _apply_webhook(db, envelope_id, esign_status)


def _apply_webhook(db: Session, envelope_id: str | None, esign_status: str) -> dict:
    if not envelope_id:
        raise HTTPException(status_code=400, detail="Missing envelope ID in webhook payload.")

    from app.models.contract import Contract as ContractModel
    contract = db.query(ContractModel).filter(ContractModel.esign_envelope_id == envelope_id).first()
    if not contract:
        logger.warning("[ESIGN webhook] Unknown envelope_id=%s — ignoring.", envelope_id)
        return {"accepted": True, "envelope_id": envelope_id, "action": "ignored"}

    contract.esign_status = esign_status
    if esign_status == "signed":
        contract.lifecycle_status = "executed"

    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action=f"esign:webhook:{esign_status}",
        new_value={"envelope_id": envelope_id, "esign_status": esign_status},
    )
    db.commit()

    # Fix 3: notify all stakeholders when the contract is fully executed
    if esign_status == "signed":
        _notify_execution(db, contract)

    return {
        "accepted": True,
        "contract_id": contract.id,
        "esign_status": esign_status,
        "lifecycle_status": contract.lifecycle_status,
    }


def _notify_execution(db: Session, contract) -> None:
    """Notify owner, all reviewers, all approvers, and counterparty on execution."""
    from app.models.user import User
    from app.models.workflow import ApprovalChain, ReviewAssignment
    from app.services import notification_service

    stakeholder_ids: set[int] = set()
    if contract.owner_id:
        stakeholder_ids.add(contract.owner_id)
    for ra in db.query(ReviewAssignment).filter(ReviewAssignment.contract_id == contract.id).all():
        stakeholder_ids.add(ra.reviewer_id)
    for ac in db.query(ApprovalChain).filter(ApprovalChain.contract_id == contract.id).all():
        stakeholder_ids.add(ac.approver_id)

    if stakeholder_ids:
        users = db.query(User).filter(User.id.in_(stakeholder_ids)).all()
        for user in users:
            notification_service.notify_lifecycle_transition(
                to=user.email,
                contract_title=contract.title or contract.original_filename,
                contract_id=contract.id,
                new_status="executed",
            )

    if contract.counterparty_email:
        notification_service.send(
            to=contract.counterparty_email,
            subject=f"[CMS] Contract executed: {contract.title or contract.original_filename}",
            body=(
                f"The contract '{contract.title or contract.original_filename}' "
                "has been fully executed and signed by all parties. Thank you."
            ),
        )


# ── External access tokens ────────────────────────────────────────────────────

def create_external_token(
    db: Session,
    contract: Contract,
    email: str,
    access_type: str,
    created_by: int,
    ttl_days: int = _TOKEN_TTL_DAYS,
) -> ExternalAccessToken:
    token = secrets.token_urlsafe(32)
    eat = ExternalAccessToken(
        contract_id=contract.id,
        token=token,
        email=email,
        access_type=access_type,
        expires_at=datetime.now(timezone.utc) + timedelta(days=ttl_days),
        created_by=created_by,
    )
    db.add(eat)
    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="external_token:created",
        user_id=created_by,
        new_value={"email": email, "access_type": access_type, "ttl_days": ttl_days},
    )
    db.commit()
    db.refresh(eat)
    return eat


def validate_external_token(db: Session, token: str) -> tuple[ExternalAccessToken, Contract]:
    eat = (
        db.query(ExternalAccessToken)
        .filter(ExternalAccessToken.token == token, ExternalAccessToken.is_active.is_(True))
        .first()
    )
    if not eat:
        raise HTTPException(status_code=404, detail="Token not found or already revoked.")
    if eat.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="Token has expired.")

    from app.models.contract import Contract as ContractModel
    contract = db.query(ContractModel).filter(ContractModel.id == eat.contract_id).first()
    if not contract:
        raise HTTPException(status_code=404, detail="Contract not found.")
    return eat, contract
