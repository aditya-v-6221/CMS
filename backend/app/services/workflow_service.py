"""
Workflow service — review/approval state machine, comments.

Transition table:
  draft            → review            (editor submits, ≥1 reviewer assigned)
  review           → approval          (all reviewers approved)
  review           → draft             (any reviewer rejects)
  approval         → pending_signature (admin approves)
  approval         → draft             (admin rejects)
  pending_signature→ executed          (esign webhook or manual)
  executed         → expired           (manual or scheduler)
  any              → terminated        (admin only)
"""

import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.contract import Contract
from app.models.workflow import ApprovalChain, ContractComment, ReviewAssignment
from app.services import audit_service

logger = logging.getLogger(__name__)

# ── Allowed transitions ────────────────────────────────────────────────────────

_ALLOWED: dict[str, set[str]] = {
    "draft":             {"review"},
    "review":            {"approval", "draft"},
    "approval":          {"pending_signature", "draft"},
    "pending_signature": {"executed"},
    "executed":          {"expired", "terminated"},
    "expired":           {"terminated"},
    "terminated":        set(),
}

_ADMIN_ONLY_TARGETS = {"terminated"}


def _assert_transition(contract: Contract, target: str, is_admin: bool = False) -> None:
    allowed = _ALLOWED.get(contract.lifecycle_status, set())
    if target not in allowed:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Cannot transition from '{contract.lifecycle_status}' to '{target}'. "
                f"Allowed targets: {sorted(allowed) or 'none'}."
            ),
        )
    if target in _ADMIN_ONLY_TARGETS and not is_admin:
        raise HTTPException(status_code=403, detail=f"Only admins can transition to '{target}'.")


def _do_transition(
    db: Session,
    contract: Contract,
    target: str,
    user_id: int,
    note: str | None = None,
) -> Contract:
    previous = contract.lifecycle_status
    contract.lifecycle_status = target
    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action=f"lifecycle:{previous}->{target}",
        user_id=user_id,
        previous_value={"lifecycle_status": previous},
        new_value={"lifecycle_status": target, "note": note},
    )
    db.commit()
    db.refresh(contract)
    return contract


# ── Lifecycle transitions ──────────────────────────────────────────────────────

def submit_for_review(db: Session, contract: Contract, user_id: int) -> Contract:
    """Editor (Sales) submits draft to Legal for review."""
    _assert_transition(contract, "review")
    reviewers = (
        db.query(ReviewAssignment)
        .filter(ReviewAssignment.contract_id == contract.id)
        .all()
    )
    if not reviewers:
        raise HTTPException(status_code=422, detail="Assign at least one reviewer before submitting for review.")
    for r in reviewers:
        r.status = "pending"
    return _do_transition(db, contract, "review", user_id)


def submit_for_approval(db: Session, contract: Contract, user_id: int) -> Contract:
    """Called automatically when all reviewers approve — moves to admin approval."""
    _assert_transition(contract, "approval")
    return _do_transition(db, contract, "approval", user_id)


def approve_contract(db: Session, contract: Contract, admin_id: int, comment: str | None) -> Contract:
    """Admin gives final approval."""
    if contract.lifecycle_status != "approval":
        raise HTTPException(status_code=422, detail="Contract is not in approval status.")

    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="approval_decision:approved",
        user_id=admin_id,
        new_value={"decision": "approved", "comment": comment},
    )
    db.commit()

    contract = _do_transition(db, contract, "pending_signature", admin_id)

    # Auto-send for eSign if counterparty email is set
    if contract.counterparty_email:
        try:
            from app.services import esign_service
            signers = [{
                "email": contract.counterparty_email,
                "name": contract.counterparty_name or contract.counterparty_email,
            }]
            esign_service.send_for_signature(db, contract, signers, admin_id)
        except Exception as exc:
            logger.warning("[WORKFLOW] Auto-eSign send failed for contract %s: %s", contract.id, exc)

    return contract


def reject_contract(db: Session, contract: Contract, admin_id: int, comment: str | None) -> Contract:
    """Admin rejects — sends back to draft."""
    if contract.lifecycle_status != "approval":
        raise HTTPException(status_code=422, detail="Contract is not in approval status.")

    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="approval_decision:rejected",
        user_id=admin_id,
        new_value={"decision": "rejected", "comment": comment},
    )
    db.commit()
    return _do_transition(db, contract, "draft", admin_id, note=f"Rejected by admin {admin_id}")


def mark_executed(db: Session, contract: Contract, user_id: int) -> Contract:
    _assert_transition(contract, "executed")
    return _do_transition(db, contract, "executed", user_id)


def mark_expired(db: Session, contract: Contract, user_id: int) -> Contract:
    _assert_transition(contract, "expired")
    return _do_transition(db, contract, "expired", user_id)


def terminate(db: Session, contract: Contract, user_id: int) -> Contract:
    _assert_transition(contract, "terminated", is_admin=True)
    return _do_transition(db, contract, "terminated", user_id)


# ── Reviewers ─────────────────────────────────────────────────────────────────

def assign_reviewers(
    db: Session,
    contract: Contract,
    assignments: list[dict],
    user_id: int,
) -> list[ReviewAssignment]:
    if contract.lifecycle_status not in ("draft", "review"):
        raise HTTPException(status_code=422, detail="Reviewers can only be assigned while contract is draft or in review.")
    added = []
    for item in assignments:
        existing = (
            db.query(ReviewAssignment)
            .filter(
                ReviewAssignment.contract_id == contract.id,
                ReviewAssignment.reviewer_id == item["user_id"],
            )
            .first()
        )
        if existing:
            existing.review_order = item.get("review_order", existing.review_order)
            added.append(existing)
        else:
            ra = ReviewAssignment(
                contract_id=contract.id,
                reviewer_id=item["user_id"],
                review_order=item.get("review_order", 1),
            )
            db.add(ra)
            added.append(ra)
    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="reviewers_assigned",
        user_id=user_id,
        new_value={"assignments": assignments},
    )
    db.commit()
    for r in added:
        db.refresh(r)
    return added


def remove_reviewer(db: Session, contract: Contract, reviewer_id: int, user_id: int) -> None:
    ra = (
        db.query(ReviewAssignment)
        .filter(ReviewAssignment.contract_id == contract.id, ReviewAssignment.reviewer_id == reviewer_id)
        .first()
    )
    if not ra:
        raise HTTPException(status_code=404, detail="Reviewer assignment not found.")
    db.delete(ra)
    audit_service.log(db, entity_type="contract", entity_id=contract.id, action="reviewer_removed",
                      user_id=user_id, new_value={"reviewer_id": reviewer_id})
    db.commit()


def get_reviewers(db: Session, contract_id: int) -> list[ReviewAssignment]:
    return (
        db.query(ReviewAssignment)
        .filter(ReviewAssignment.contract_id == contract_id)
        .order_by(ReviewAssignment.review_order)
        .all()
    )


def record_review_decision(
    db: Session,
    contract: Contract,
    reviewer_id: int,
    decision: str,
    comment: str | None,
) -> Contract:
    """Legal reviewer approves or rejects. On full approval → auto-advance to admin approval."""
    ra = (
        db.query(ReviewAssignment)
        .filter(ReviewAssignment.contract_id == contract.id, ReviewAssignment.reviewer_id == reviewer_id)
        .first()
    )
    if not ra:
        raise HTTPException(status_code=403, detail="You are not assigned as a reviewer for this contract.")
    if contract.lifecycle_status != "review":
        raise HTTPException(status_code=422, detail="Contract is not in review status.")
    if decision not in ("approved", "rejected"):
        raise HTTPException(status_code=422, detail="Decision must be 'approved' or 'rejected'.")

    ra.status = decision
    ra.comments = comment
    ra.reviewed_at = datetime.now(timezone.utc)
    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action=f"review_decision:{decision}",
        user_id=reviewer_id,
        new_value={"decision": decision, "comment": comment},
    )

    if decision == "rejected":
        db.commit()
        return _do_transition(db, contract, "draft", reviewer_id, note=f"Rejected by reviewer {reviewer_id}")

    # All reviewers approved → auto-advance to admin approval
    min_order = (
        db.query(ReviewAssignment.review_order)
        .filter(ReviewAssignment.contract_id == contract.id)
        .order_by(ReviewAssignment.review_order)
        .scalar()
    )
    remaining = (
        db.query(ReviewAssignment)
        .filter(
            ReviewAssignment.contract_id == contract.id,
            ReviewAssignment.review_order == min_order,
            ReviewAssignment.status != "approved",
        )
        .count()
    )
    db.commit()
    db.refresh(contract)
    if remaining == 0:
        contract = _do_transition(db, contract, "approval", reviewer_id)
    return contract


# ── Comments ──────────────────────────────────────────────────────────────────

def get_comments(db: Session, contract_id: int) -> list[ContractComment]:
    from app.models.user import User
    rows = (
        db.query(ContractComment, User.full_name)
        .join(User, User.id == ContractComment.user_id)
        .filter(ContractComment.contract_id == contract_id)
        .order_by(ContractComment.created_at)
        .all()
    )
    comments = []
    for comment, full_name in rows:
        comment.user_name = full_name
        comments.append(comment)
    return comments


def add_comment(
    db: Session,
    contract_id: int,
    user_id: int,
    content: str,
    comment_type: str = "general",
) -> ContractComment:
    comment = ContractComment(
        contract_id=contract_id,
        user_id=user_id,
        content=content,
        comment_type=comment_type,
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return comment


def resolve_comment(db: Session, comment_id: int, user_id: int) -> ContractComment:
    comment = db.query(ContractComment).filter(ContractComment.id == comment_id).first()
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found.")
    comment.is_resolved = True
    db.commit()
    db.refresh(comment)
    return comment


# ── Lifecycle history ──────────────────────────────────────────────────────────

def get_lifecycle_history(db: Session, contract_id: int) -> list:
    from app.models.audit_log import AuditLog
    return (
        db.query(AuditLog)
        .filter(
            AuditLog.entity_type == "contract",
            AuditLog.entity_id == contract_id,
            AuditLog.action.like("lifecycle:%"),
        )
        .order_by(AuditLog.created_at)
        .all()
    )
