"""
Search service — FTS5 full-text search + filter-based repository queries.

Two modes:
  1. FTS-only  — `q` provided, no filters  → ranked by BM25
  2. Hybrid    — `q` + filters              → FTS rowids intersected with SQL filters
  3. Filter-only — no `q`                  → pure SQL filter query (no FTS overhead)
"""

from datetime import date, datetime, timedelta

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.db import fts_search
from app.models.contract import Contract
from app.models.user import User
from app.services.contract_service import CSV_HEADERS, to_csv_row


def _apply_access_filter(query, current_user: User):
    """
    Mirrors the 5-grant hierarchy in rbac.get_contract_with_access()
    but as a SQL filter so search results are scoped to accessible contracts.

    Grants (same priority order as rbac.py):
      1. admin      — sees everything, no filter needed
      2. owner      — owner_id = user.id
      3. department — contract.department = user.department (both must be set)
      4. reviewer   — EXISTS in review_assignments
      5. approver   — EXISTS in approval_chains
    """
    from app.models.workflow import ApprovalChain, ReviewAssignment

    if current_user.role == "admin":
        return query  # unrestricted

    conditions = [Contract.owner_id == current_user.id]

    if current_user.department:
        conditions.append(
            Contract.department.ilike(current_user.department)
        )

    reviewer_ids = (
        query.session.query(ReviewAssignment.contract_id)
        .filter(ReviewAssignment.reviewer_id == current_user.id)
        .scalar_subquery()
    )
    conditions.append(Contract.id.in_(reviewer_ids))

    approver_ids = (
        query.session.query(ApprovalChain.contract_id)
        .filter(ApprovalChain.approver_id == current_user.id)
        .scalar_subquery()
    )
    conditions.append(Contract.id.in_(approver_ids))

    return query.filter(or_(*conditions))


def search(
    db: Session,
    *,
    q: str | None = None,
    lifecycle_status: str | None = None,
    jurisdiction: str | None = None,
    contract_type: str | None = None,
    counterparty: str | None = None,
    department: str | None = None,
    owner_id: int | None = None,
    expiring_in: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    current_user: User | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[Contract], int]:
    """
    Unified search entry point.
    - With `q`: runs FTS5 MATCH, then filters the ranked ID list through SQL predicates.
    - Without `q`: pure SQL filter query ordered by created_at DESC.
    Returns (items, total).
    """
    query = db.query(Contract)

    if current_user is not None:
        query = _apply_access_filter(query, current_user)

    if q and q.strip():
        # Get ranked IDs from FTS5 (up to 500 candidates before SQL filtering)
        ranked_ids = fts_search(db, q.strip(), limit=500)
        if not ranked_ids:
            return [], 0
        query = query.filter(Contract.id.in_(ranked_ids))

    # Apply SQL filters
    if lifecycle_status:
        query = query.filter(Contract.lifecycle_status == lifecycle_status)
    if jurisdiction:
        query = query.filter(Contract.jurisdiction == jurisdiction)
    if contract_type:
        query = query.filter(Contract.contract_type == contract_type)
    if counterparty:
        query = query.filter(Contract.counterparty_name.ilike(f"%{counterparty}%"))
    if department:
        query = query.filter(Contract.department.ilike(f"%{department}%"))
    if owner_id:
        query = query.filter(Contract.owner_id == owner_id)
    if expiring_in is not None:
        cutoff = datetime.utcnow().date() + timedelta(days=expiring_in)
        query = query.filter(Contract.expiry_date <= cutoff)
    if date_from:
        query = query.filter(Contract.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        query = query.filter(Contract.created_at <= datetime.combine(date_to, datetime.max.time()))

    total = query.count()

    if q and q.strip():
        # Preserve FTS rank order: fetch all filtered IDs then re-sort by ranked_ids position
        filtered = {c.id: c for c in query.all()}
        ordered = [filtered[rid] for rid in ranked_ids if rid in filtered]
        return ordered[skip: skip + limit], total
    else:
        items = query.order_by(Contract.created_at.desc()).offset(skip).limit(limit).all()
        return items, total


def csv_export(
    db: Session,
    *,
    q: str | None = None,
    lifecycle_status: str | None = None,
    jurisdiction: str | None = None,
    contract_type: str | None = None,
    current_user: User | None = None,
) -> tuple[list[str], list[list[str]]]:
    """
    Return (headers, rows) for CSV streaming.
    Applies the same search logic with a high limit — no pagination.
    """
    items, _ = search(
        db,
        q=q,
        lifecycle_status=lifecycle_status,
        jurisdiction=jurisdiction,
        contract_type=contract_type,
        current_user=current_user,
        limit=10_000,
    )
    return CSV_HEADERS, [to_csv_row(c) for c in items]
