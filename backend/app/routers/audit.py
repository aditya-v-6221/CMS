from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.rbac import get_contract_with_access, get_current_user, require_admin
from app.db import get_db
from app.models.user import User
from app.schemas.audit import AuditLogListResponse, AuditLogResponse
from app.services import audit_service

router = APIRouter()


@router.get("", response_model=AuditLogListResponse)
def list_audit_logs(
    entity_type: str | None = Query(default=None),
    entity_id: int | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Full audit log — admin only."""
    items, total = audit_service.get_logs(
        db, entity_type=entity_type, entity_id=entity_id, skip=skip, limit=limit
    )
    return AuditLogListResponse(items=items, total=total)


@router.get("/contracts/{contract_id}", response_model=AuditLogListResponse)
def contract_audit_log(
    contract_id: int,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Audit history for a single contract — any user with contract access."""
    contract = get_contract_with_access(db, contract_id, current_user)
    items, total = audit_service.get_logs(
        db,
        entity_type="contract",
        entity_id=contract_id,
        since=contract.created_at,
        skip=skip,
        limit=limit,
    )
    return AuditLogListResponse(items=items, total=total)
