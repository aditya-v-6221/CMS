import csv
import io
import os
import shutil
import tempfile
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.core.rbac import get_contract_with_access, get_current_user, require_admin, require_editor_or_above
from app.db import get_db
from app.models.user import User
from app.schemas.contract import (
    ChangeStatusUpdate, ContractChangeResponse, ContractListResponse,
    ContractResponse, ContractStatusResponse, ContractUpdate,
    ContractVersionResponse, GeneratedPdfResponse, ProposeChangeRequest,
    ReviewedContentUpdate,
)
from app.services import contract_service, ner_service, version_service
from app.utils.enums import CONTRACT_TYPES, JURISDICTIONS

router = APIRouter()


@router.post("/extract")
def extract_contract_entities(
    file: UploadFile,
    _: User = Depends(require_editor_or_above),
):
    """
    Extract NER entities from an uploaded PDF/DOCX.
    Returns a partial dict — never blocks upload on failure.
    Fields returned: title, counterparty_name, governing_law, department, effective_date, expiry_date.
    """
    suffix = Path(file.filename or "upload").suffix or ".pdf"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name
    try:
        return ner_service.extract_entities(tmp_path)
    finally:
        os.unlink(tmp_path)


@router.post("", response_model=ContractResponse, status_code=status.HTTP_201_CREATED)
def create_contract(
    file: UploadFile,
    title: str | None = Form(default=None),
    description: str | None = Form(default=None),
    contract_type: str | None = Form(default=None),
    department: str | None = Form(default=None),
    jurisdiction: str | None = Form(default=None),
    governing_law: str | None = Form(default=None),
    data_region: str | None = Form(default=None),
    counterparty_name: str | None = Form(default=None),
    counterparty_email: str | None = Form(default=None),
    effective_date: date | None = Form(default=None),
    expiry_date: date | None = Form(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor_or_above),
):
    if jurisdiction and jurisdiction not in JURISDICTIONS:
        raise HTTPException(status_code=422, detail=f"jurisdiction must be one of {JURISDICTIONS}")
    if contract_type and contract_type not in CONTRACT_TYPES:
        raise HTTPException(status_code=422, detail=f"contract_type must be one of {CONTRACT_TYPES}")

    return contract_service.create_contract(
        db,
        owner_id=current_user.id,
        file=file,
        title=title,
        description=description,
        contract_type=contract_type,
        department=department,
        jurisdiction=jurisdiction,
        governing_law=governing_law,
        data_region=data_region,
        counterparty_name=counterparty_name,
        counterparty_email=counterparty_email,
        effective_date=effective_date,
        expiry_date=expiry_date,
    )


@router.post("/upload", response_model=ContractResponse, status_code=status.HTTP_201_CREATED)
def upload_contract(
    file: UploadFile,
    title: str | None = Form(default=None),
    description: str | None = Form(default=None),
    contract_type: str | None = Form(default=None),
    department: str | None = Form(default=None),
    jurisdiction: str | None = Form(default=None),
    governing_law: str | None = Form(default=None),
    data_region: str | None = Form(default=None),
    counterparty_name: str | None = Form(default=None),
    counterparty_email: str | None = Form(default=None),
    effective_date: date | None = Form(default=None),
    expiry_date: date | None = Form(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor_or_above),
):
    return create_contract(
        file=file,
        title=title,
        description=description,
        contract_type=contract_type,
        department=department,
        jurisdiction=jurisdiction,
        governing_law=governing_law,
        data_region=data_region,
        counterparty_name=counterparty_name,
        counterparty_email=counterparty_email,
        effective_date=effective_date,
        expiry_date=expiry_date,
        db=db,
        current_user=current_user,
    )


@router.get("", response_model=ContractListResponse)
def list_contracts(
    lifecycle_status: str | None = Query(default=None),
    jurisdiction: str | None = Query(default=None),
    contract_type: str | None = Query(default=None),
    counterparty: str | None = Query(default=None),
    department: str | None = Query(default=None),
    owner_id: int | None = Query(default=None),
    expiring_in: int | None = Query(default=None, description="Contracts expiring within N days"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    items, total = contract_service.list_contracts(
        db,
        lifecycle_status=lifecycle_status,
        jurisdiction=jurisdiction,
        contract_type=contract_type,
        counterparty=counterparty,
        department=department,
        owner_id=owner_id,
        expiring_in=expiring_in,
        date_from=date_from,
        date_to=date_to,
        skip=skip,
        limit=limit,
    )
    return ContractListResponse(items=items, total=total)


@router.get("/export")
def export_csv(
    lifecycle_status: str | None = Query(default=None),
    jurisdiction: str | None = Query(default=None),
    contract_type: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    items, _ = contract_service.list_contracts(
        db,
        lifecycle_status=lifecycle_status,
        jurisdiction=jurisdiction,
        contract_type=contract_type,
        limit=10_000,
    )

    def _stream():
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(contract_service.CSV_HEADERS)
        yield buf.getvalue()
        for contract in items:
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(contract_service.to_csv_row(contract))
            yield buf.getvalue()

    return StreamingResponse(
        _stream(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=contracts.csv"},
    )


@router.get("/{contract_id}/status", response_model=ContractStatusResponse)
def contract_status(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from datetime import date as date_type
    from app.models.user import User as UserModel
    from app.models.workflow import ContractComment, ReviewAssignment
    from app.schemas.contract import ReviewerStatusItem

    contract = get_contract_with_access(db, contract_id, current_user)

    reviewer_rows = (
        db.query(ReviewAssignment, UserModel.full_name)
        .join(UserModel, UserModel.id == ReviewAssignment.reviewer_id)
        .filter(ReviewAssignment.contract_id == contract_id)
        .order_by(ReviewAssignment.review_order)
        .all()
    )
    reviewers = [
        ReviewerStatusItem(
            reviewer_id=ra.reviewer_id,
            reviewer_name=full_name,
            review_order=ra.review_order,
            status=ra.status,
            reviewed_at=ra.reviewed_at,
        )
        for ra, full_name in reviewer_rows
    ]

    total_comments = db.query(ContractComment).filter(ContractComment.contract_id == contract_id).count()
    open_comments = db.query(ContractComment).filter(
        ContractComment.contract_id == contract_id,
        ContractComment.is_resolved.is_(False),
    ).count()

    days_until_expiry = None
    if contract.expiry_date:
        days_until_expiry = (contract.expiry_date - date_type.today()).days

    return ContractStatusResponse(
        id=contract.id,
        title=contract.title,
        lifecycle_status=contract.lifecycle_status,
        jurisdiction=contract.jurisdiction,
        esign_provider=contract.esign_provider,
        esign_status=contract.esign_status,
        esign_envelope_id=contract.esign_envelope_id,
        days_until_expiry=days_until_expiry,
        owner_id=contract.owner_id,
        reviewers=reviewers,
        open_comment_count=open_comments,
        total_comment_count=total_comments,
    )


@router.get("/{contract_id}/download")
def download_contract(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Download the original uploaded file. Accessible to anyone with contract access."""
    contract = get_contract_with_access(db, contract_id, current_user)
    abs_path = contract_service.resolve_path(contract.file_path) if contract.file_path else ""
    if not abs_path or not os.path.exists(abs_path):
        raise HTTPException(status_code=404, detail="File not found on server")
    filename = contract.original_filename or f"contract_{contract_id}.pdf"
    return FileResponse(
        abs_path,
        media_type="application/octet-stream",
        filename=filename,
    )


@router.get("/{contract_id}/versions", response_model=list[ContractVersionResponse])
def list_versions(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all content versions for this contract."""
    contract = get_contract_with_access(db, contract_id, current_user)
    version_service.ensure_initial_version(db, contract, current_user.id)
    db.commit()
    return version_service.list_versions(db, contract_id)


@router.post("/{contract_id}/propose-change", response_model=ContractChangeResponse)
def propose_change(
    contract_id: int,
    payload: ProposeChangeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor_or_above),
):
    contract = get_contract_with_access(db, contract_id, current_user)
    return version_service.propose_change(
        db,
        contract,
        field_path=payload.field_path,
        original_text=payload.original_text,
        proposed_text=payload.proposed_text,
        user_id=current_user.id,
    )


@router.get("/{contract_id}/changes", response_model=list[ContractChangeResponse])
@router.get("/{contract_id}/diff", response_model=list[ContractChangeResponse])
def list_changes(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List tracked changes for the current review version. Accessible to any user with contract access."""
    get_contract_with_access(db, contract_id, current_user)
    return version_service.get_changes(db, contract_id)


@router.patch("/{contract_id}/changes/{change_id}", response_model=ContractChangeResponse)
def update_change(
    contract_id: int,
    change_id: int,
    payload: ChangeStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Admin-only: accept or reject a specific tracked change."""
    get_contract_with_access(db, contract_id, current_user)
    return version_service.update_change_status(db, contract_id, change_id, payload.status)


@router.post("/{contract_id}/changes/{change_id}/decision", response_model=ContractChangeResponse)
def decide_change(
    contract_id: int,
    change_id: int,
    payload: ChangeStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    get_contract_with_access(db, contract_id, current_user)
    return version_service.update_change_status(db, contract_id, change_id, payload.status)


@router.post("/{contract_id}/review-approve", response_model=ContractVersionResponse)
def approve_review_changes(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    contract = get_contract_with_access(db, contract_id, current_user)
    return version_service.approve_review_version(db, contract, current_user.id)


@router.get("/{contract_id}/final-preview")
def final_preview_document(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    Admin-only: generate the signing-ready PDF from the merged reviewed content.
    Uses the version service — generates a clean PDF from the final merged text,
    never edits the original PDF in-place.
    """
    contract = get_contract_with_access(db, contract_id, current_user)

    review = version_service._get_review_version(db, contract)
    if not review and not contract.reviewed_content:
        # No reviewer edits yet — serve original PDF if available
        original_path = None
        if contract.original_pdf_url:
            original_path = contract_service.resolve_path(contract.original_pdf_url)
        elif contract.file_type == "pdf":
            original_path = contract_service.resolve_path(contract.file_path)
        if original_path and os.path.exists(original_path):
            return FileResponse(original_path, media_type="application/pdf")
        raise HTTPException(status_code=404, detail="No reviewed version available yet")

    pdf_bytes = version_service.generate_final_pdf(db, contract)
    from fastapi.responses import Response
    return Response(content=pdf_bytes, media_type="application/pdf")


@router.post("/{contract_id}/generate-pdf", response_model=GeneratedPdfResponse)
def generate_pdf(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor_or_above),
):
    contract = get_contract_with_access(db, contract_id, current_user)
    pdf_path = version_service.generate_final_pdf_path(db, contract)
    current_version = version_service.get_current_version(db, contract)
    if not current_version:
        raise HTTPException(status_code=404, detail="No contract version available")
    return GeneratedPdfResponse(
        contract_id=contract.id,
        version_id=current_version.id,
        status=current_version.status,
        pdf_path=pdf_path,
    )


@router.get("/{contract_id}/generated-pdf")
def generated_pdf(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    contract = get_contract_with_access(db, contract_id, current_user)
    pdf_path = version_service.generate_final_pdf_path(db, contract)
    filename = f"contract_{contract_id}_generated.pdf"
    return FileResponse(pdf_path, media_type="application/pdf", filename=filename)


@router.get("/{contract_id}/preview")
def preview_contract_text(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return extracted plain text from the contract file. Accessible to anyone with contract access."""
    contract = get_contract_with_access(db, contract_id, current_user)
    return contract_service.get_contract_text(contract)


@router.put("/{contract_id}/reviewed-content", response_model=ContractResponse)
def save_reviewed_content(
    contract_id: int,
    payload: ReviewedContentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Save reviewer's text edits.
    Requires the caller to be an admin OR a formally assigned reviewer for this contract.
    """
    from app.models.workflow import ReviewAssignment

    contract = get_contract_with_access(db, contract_id, current_user)

    if current_user.role != "admin":
        is_assigned = (
            db.query(ReviewAssignment)
            .filter(
                ReviewAssignment.contract_id == contract_id,
                ReviewAssignment.reviewer_id == current_user.id,
            )
            .first()
        )
        if not is_assigned:
            raise HTTPException(
                status_code=403,
                detail="Only formally assigned reviewers can edit contract content.",
            )

    # Save a review snapshot into the versioned HTML flow.
    try:
        version_service.save_review_snapshot(db, contract, payload.reviewed_content, current_user.id)
    except Exception:
        pass  # Keep legacy text save non-blocking while the UI transitions.

    # Also update the legacy field so the rest of the app still works
    contract.reviewed_content = payload.reviewed_content
    db.commit()
    db.refresh(contract)
    return contract


@router.get("/{contract_id}", response_model=ContractResponse)
def get_contract(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return get_contract_with_access(db, contract_id, current_user)


@router.patch("/{contract_id}", response_model=ContractResponse)
def update_contract(
    contract_id: int,
    payload: ContractUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor_or_above),
):
    contract = get_contract_with_access(db, contract_id, current_user)
    return contract_service.update_contract(
        db,
        contract,
        payload.model_dump(exclude_none=True),
        user_id=current_user.id,
    )


@router.delete("/{contract_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contract(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    contract = contract_service.get_contract(db, contract_id)
    if not contract:
        raise HTTPException(status_code=404, detail="Contract not found")
    contract_service.delete_contract(db, contract, user_id=current_user.id)
