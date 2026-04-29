import json
import shutil
import uuid
from datetime import date
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.template import ContractTemplate
from app.services import audit_service


def _tags_to_str(tags: list[str] | None) -> str | None:
    if tags is None:
        return None
    return json.dumps(tags)


def _upload_dir() -> Path:
    from app.core.config import settings

    p = Path(settings.UPLOAD_DIR).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def _substitute_placeholders(content: str, subs: dict[str, str]) -> str:
    """Replace {{key}} placeholders in template content with actual values."""
    import re
    def replacer(m):
        key = m.group(1).strip()
        return subs.get(key, m.group(0))  # leave unreplaced if no value provided
    return re.sub(r"\{\{([^}]+)\}\}", replacer, content)


def _generate_pdf_from_content(title: str, content: str) -> tuple[str, str, int]:
    from app.services.version_service import _html_to_pdf_bytes, text_to_html

    html = text_to_html(content)
    pdf_bytes = _html_to_pdf_bytes(title, html)
    dest = _upload_dir() / f"{uuid.uuid4().hex}_from_template.pdf"
    dest.write_bytes(pdf_bytes)
    return str(dest), "pdf", dest.stat().st_size


def create_template(
    db: Session,
    *,
    title: str,
    description: str | None = None,
    contract_type: str | None = None,
    jurisdiction: str | None = None,
    governing_law: str | None = None,
    content: str | None = None,
    file_path: str | None = None,
    tags: list[str] | None = None,
    created_by: int,
) -> ContractTemplate:
    template = ContractTemplate(
        title=title.strip(),
        description=description,
        contract_type=contract_type,
        jurisdiction=jurisdiction,
        governing_law=governing_law,
        content=content,
        file_path=file_path,
        tags=_tags_to_str(tags),
        is_active=True,
        created_by=created_by,
    )
    db.add(template)
    db.flush()
    audit_service.log(
        db,
        entity_type="template",
        entity_id=template.id,
        action="created",
        user_id=created_by,
        new_value={
            "title": title,
            "contract_type": contract_type,
            "jurisdiction": jurisdiction,
            "is_active": True,
        },
    )
    db.commit()
    db.refresh(template)
    return template


def get_template(db: Session, template_id: int) -> ContractTemplate | None:
    return db.query(ContractTemplate).filter(ContractTemplate.id == template_id).first()


def list_templates(
    db: Session,
    *,
    active_only: bool = True,
    contract_type: str | None = None,
    jurisdiction: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[ContractTemplate], int]:
    q = db.query(ContractTemplate)
    if active_only:
        q = q.filter(ContractTemplate.is_active.is_(True))
    if contract_type:
        q = q.filter(ContractTemplate.contract_type == contract_type)
    if jurisdiction:
        q = q.filter(ContractTemplate.jurisdiction == jurisdiction)
    q = q.order_by(ContractTemplate.created_at.desc())
    total = q.count()
    return q.offset(skip).limit(limit).all(), total


def update_template(
    db: Session,
    template: ContractTemplate,
    data: dict,
    user_id: int,
) -> ContractTemplate:
    previous = {k: getattr(template, k) for k in data if hasattr(template, k)}
    for key, value in data.items():
        if key == "tags":
            setattr(template, "tags", _tags_to_str(value))
        elif hasattr(template, key):
            setattr(template, key, value)
    audit_service.log(
        db,
        entity_type="template",
        entity_id=template.id,
        action="updated",
        user_id=user_id,
        previous_value=previous,
        new_value=data,
    )
    db.commit()
    db.refresh(template)
    return template


def deactivate_template(
    db: Session,
    template: ContractTemplate,
    user_id: int,
) -> ContractTemplate:
    previous = {"is_active": template.is_active}
    template.is_active = False
    audit_service.log(
        db,
        entity_type="template",
        entity_id=template.id,
        action="deactivated",
        user_id=user_id,
        previous_value=previous,
        new_value={"is_active": False},
    )
    db.commit()
    db.refresh(template)
    return template


def create_contract_from_template(
    db: Session,
    *,
    template_id: int,
    owner_id: int,
    title: str | None = None,
    description: str | None = None,
    counterparty_name: str | None = None,
    counterparty_email: str | None = None,
    effective_date: date | None = None,
    expiry_date: date | None = None,
    department: str | None = None,
    jurisdiction: str | None = None,
    governing_law: str | None = None,
    contract_type: str | None = None,
):
    from app.models.contract import Contract
    from app.services import version_service

    template = get_template(db, template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    if not template.is_active:
        raise HTTPException(status_code=422, detail="Template is inactive and cannot be used")

    effective_title = title or template.title
    resolved_governing_law = governing_law or template.governing_law
    resolved_jurisdiction = jurisdiction or template.jurisdiction
    resolved_contract_type = contract_type or template.contract_type

    # Build substitution map for {{placeholder}} variables in template content
    subs: dict[str, str] = {}
    if counterparty_name:
        subs["counterparty_name"] = counterparty_name
    if counterparty_email:
        subs["counterparty_email"] = counterparty_email
    if effective_date:
        subs["effective_date"] = str(effective_date)
    if expiry_date:
        subs["expiry_date"] = str(expiry_date)
    if department:
        subs["department"] = department
    if resolved_governing_law:
        subs["governing_law"] = resolved_governing_law
    if resolved_jurisdiction:
        subs["jurisdiction"] = resolved_jurisdiction
    if resolved_contract_type:
        subs["contract_type"] = resolved_contract_type
    subs["title"] = effective_title

    if template.content:
        filled_content = _substitute_placeholders(template.content, subs)
        stored_path, file_type, size = _generate_pdf_from_content(effective_title, filled_content)
        original_filename = f"{effective_title.replace(' ', '_')}.pdf"
    elif template.file_path:
        src = Path(template.file_path)
        if not src.exists():
            raise HTTPException(status_code=422, detail="Template file_path does not exist on server")
        suffix = src.suffix.lower().lstrip(".")
        if suffix not in ("pdf", "docx"):
            raise HTTPException(status_code=422, detail=f"Unsupported template file type: {suffix}")
        dest_name = f"{uuid.uuid4().hex}_from_template.{suffix}"
        dest = _upload_dir() / dest_name
        shutil.copy2(str(src), str(dest))
        stored_path = str(dest)
        file_type = suffix
        size = dest.stat().st_size
        original_filename = src.name
    else:
        raise HTTPException(
            status_code=422,
            detail="Template has neither content nor file_path; cannot generate a contract file.",
        )

    contract = Contract(
        original_filename=original_filename,
        file_path=stored_path,
        original_pdf_url=stored_path if file_type == "pdf" else None,
        file_type=file_type,
        file_size_bytes=size,
        title=effective_title,
        description=description or template.description,
        contract_type=resolved_contract_type,
        department=department,
        jurisdiction=resolved_jurisdiction,
        governing_law=resolved_governing_law,
        counterparty_name=counterparty_name,
        counterparty_email=counterparty_email,
        effective_date=effective_date,
        expiry_date=expiry_date,
        lifecycle_status="draft",
        owner_id=owner_id,
        template_id=template_id,
        reviewed_content=_substitute_placeholders(template.content, subs) if template.content else None,
    )
    db.add(contract)
    db.flush()

    try:
        # Pass filled_content directly so v1 is built from clean paragraphs,
        # not from PDF extraction which fragments wrapped lines into tiny blocks.
        version_service.ensure_initial_version(
            db, contract, owner_id,
            text_override=filled_content if template.content else None,
        )
    except Exception:
        pass

    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="created_from_template",
        user_id=owner_id,
        new_value={
            "template_id": template_id,
            "template_title": template.title,
            "title": effective_title,
            "lifecycle_status": "draft",
        },
    )
    db.commit()
    db.refresh(contract)
    return contract
