import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.rbac import get_current_user, require_editor_or_above
from app.db import get_db
from app.models.user import User
from app.schemas.contract import ContractListResponse
from app.services import search_service

router = APIRouter()


@router.get("", response_model=ContractListResponse)
def full_text_search(
    q: str = Query(description="Full-text search query (FTS5 MATCH)"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """FTS5-ranked search across title, description, counterparty_name, contract_type, governing_law."""
    items, total = search_service.search(db, q=q, current_user=current_user, skip=skip, limit=limit)
    return ContractListResponse(items=items, total=total)


@router.get("/repository", response_model=ContractListResponse)
def repository(
    q: str | None = Query(default=None, description="Optional full-text query (combined with filters)"),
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
    current_user: User = Depends(get_current_user),
):
    """Full repository with optional FTS + all SQL filters combined."""
    items, total = search_service.search(
        db,
        q=q,
        lifecycle_status=lifecycle_status,
        jurisdiction=jurisdiction,
        contract_type=contract_type,
        counterparty=counterparty,
        department=department,
        owner_id=owner_id,
        expiring_in=expiring_in,
        date_from=date_from,
        date_to=date_to,
        current_user=current_user,
        skip=skip,
        limit=limit,
    )
    return ContractListResponse(items=items, total=total)


@router.get("/repository/export")
def repository_export(
    q: str | None = Query(default=None),
    lifecycle_status: str | None = Query(default=None),
    jurisdiction: str | None = Query(default=None),
    contract_type: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor_or_above),
):
    """Stream a CSV of the current repository filter results."""
    headers, rows = search_service.csv_export(
        db,
        q=q,
        lifecycle_status=lifecycle_status,
        jurisdiction=jurisdiction,
        contract_type=contract_type,
        current_user=current_user,
    )

    def _stream():
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(headers)
        yield buf.getvalue()
        for row in rows:
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(row)
            yield buf.getvalue()

    return StreamingResponse(
        _stream(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=repository.csv"},
    )
