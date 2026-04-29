from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.rbac import get_current_user, require_admin, require_editor_or_above
from app.db import get_db
from app.models.user import User
from app.schemas.contract import ContractResponse
from app.schemas.template import (
    InstantiateTemplateRequest,
    TemplateCreate,
    TemplateListResponse,
    TemplateResponse,
    TemplateUpdate,
)
from app.services import template_service

router = APIRouter()


@router.post("", response_model=TemplateResponse, status_code=status.HTTP_201_CREATED)
def create_template(
    payload: TemplateCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return template_service.create_template(
        db,
        title=payload.title,
        description=payload.description,
        contract_type=payload.contract_type,
        jurisdiction=payload.jurisdiction,
        governing_law=payload.governing_law,
        content=payload.content,
        file_path=payload.file_path,
        tags=payload.tags,
        created_by=current_user.id,
    )


@router.get("", response_model=TemplateListResponse)
def list_templates(
    contract_type: str | None = Query(default=None),
    jurisdiction: str | None = Query(default=None),
    include_inactive: bool = Query(default=False),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if include_inactive and current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admins can list inactive templates.",
        )
    items, total = template_service.list_templates(
        db,
        active_only=not include_inactive,
        contract_type=contract_type,
        jurisdiction=jurisdiction,
        skip=skip,
        limit=limit,
    )
    return TemplateListResponse(items=items, total=total)


@router.get("/{template_id}", response_model=TemplateResponse)
def get_template(
    template_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    template = template_service.get_template(db, template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    return template


@router.patch("/{template_id}", response_model=TemplateResponse)
def update_template(
    template_id: int,
    payload: TemplateUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    template = template_service.get_template(db, template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    data = payload.model_dump(exclude_none=True)
    return template_service.update_template(db, template, data, user_id=current_user.id)


@router.delete("/{template_id}", response_model=TemplateResponse)
def deactivate_template(
    template_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    template = template_service.get_template(db, template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    if not template.is_active:
        raise HTTPException(status_code=422, detail="Template is already inactive")
    return template_service.deactivate_template(db, template, user_id=current_user.id)


@router.post(
    "/{template_id}/instantiate",
    response_model=ContractResponse,
    status_code=status.HTTP_201_CREATED,
)
def instantiate_template(
    template_id: int,
    payload: InstantiateTemplateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor_or_above),
):
    return template_service.create_contract_from_template(
        db,
        template_id=template_id,
        owner_id=current_user.id,
        title=payload.title,
        description=payload.description,
        counterparty_name=payload.counterparty_name,
        counterparty_email=payload.counterparty_email,
        effective_date=payload.effective_date,
        expiry_date=payload.expiry_date,
        department=payload.department,
        jurisdiction=payload.jurisdiction,
        governing_law=payload.governing_law,
        contract_type=payload.contract_type,
    )
