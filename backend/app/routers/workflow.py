from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.rbac import get_contract_with_access, get_current_user, require_admin, require_editor_or_above
from app.db import get_db
from app.models.user import User
from app.schemas.contract import ContractResponse
from app.schemas.workflow import (
    AddCommentRequest,
    ApprovalDecisionRequest,
    AssignReviewersRequest,
    CommentResponse,
    LifecycleHistoryEntry,
    ReviewAssignmentResponse,
    ReviewDecisionRequest,
)
from app.services import workflow_service

router = APIRouter()


# ── Lifecycle transitions ──────────────────────────────────────────────────────

@router.post("/{contract_id}/submit-for-review", response_model=ContractResponse)
def submit_for_review(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor_or_above),
):
    """Sales submits draft to Legal for review."""
    contract = get_contract_with_access(db, contract_id, current_user)
    return workflow_service.submit_for_review(db, contract, current_user.id)


@router.post("/{contract_id}/approve", response_model=ContractResponse)
def approve_contract(
    contract_id: int,
    payload: ApprovalDecisionRequest = ApprovalDecisionRequest(),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Admin gives final approval."""
    contract = get_contract_with_access(db, contract_id, current_user)
    return workflow_service.approve_contract(db, contract, current_user.id, payload.comment)


@router.post("/{contract_id}/reject", response_model=ContractResponse)
def reject_contract(
    contract_id: int,
    payload: ApprovalDecisionRequest = ApprovalDecisionRequest(),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Admin rejects — sends back to draft."""
    contract = get_contract_with_access(db, contract_id, current_user)
    return workflow_service.reject_contract(db, contract, current_user.id, payload.comment)


@router.post("/{contract_id}/mark-executed", response_model=ContractResponse)
def mark_executed(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor_or_above),
):
    contract = get_contract_with_access(db, contract_id, current_user)
    return workflow_service.mark_executed(db, contract, current_user.id)


@router.post("/{contract_id}/terminate", response_model=ContractResponse)
def terminate(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    contract = get_contract_with_access(db, contract_id, current_user)
    return workflow_service.terminate(db, contract, current_user.id)


@router.get("/{contract_id}/lifecycle-history", response_model=list[LifecycleHistoryEntry])
def lifecycle_history(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_contract_with_access(db, contract_id, current_user)
    return workflow_service.get_lifecycle_history(db, contract_id)


# ── Reviewers (Legal team) ────────────────────────────────────────────────────

@router.post("/{contract_id}/reviewers", response_model=list[ReviewAssignmentResponse])
def assign_reviewers(
    contract_id: int,
    payload: AssignReviewersRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor_or_above),
):
    contract = get_contract_with_access(db, contract_id, current_user)
    assignments = [a.model_dump() for a in payload.assignments]
    return workflow_service.assign_reviewers(db, contract, assignments, current_user.id)


@router.get("/{contract_id}/reviewers", response_model=list[ReviewAssignmentResponse])
def get_reviewers(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_contract_with_access(db, contract_id, current_user)
    return workflow_service.get_reviewers(db, contract_id)


@router.delete("/{contract_id}/reviewers/{reviewer_id}", status_code=204)
def remove_reviewer(
    contract_id: int,
    reviewer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor_or_above),
):
    contract = get_contract_with_access(db, contract_id, current_user)
    workflow_service.remove_reviewer(db, contract, reviewer_id, current_user.id)


@router.post("/{contract_id}/reviewers/decision", response_model=ContractResponse)
def review_decision(
    contract_id: int,
    payload: ReviewDecisionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Legal reviewer approves or rejects. Full approval auto-advances to admin."""
    contract = get_contract_with_access(db, contract_id, current_user)
    return workflow_service.record_review_decision(
        db, contract, current_user.id, payload.decision, payload.comment
    )


# ── Comments ──────────────────────────────────────────────────────────────────

@router.get("/{contract_id}/comments", response_model=list[CommentResponse])
def get_comments(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_contract_with_access(db, contract_id, current_user)
    return workflow_service.get_comments(db, contract_id)


@router.post("/{contract_id}/comments", response_model=CommentResponse, status_code=201)
def add_comment(
    contract_id: int,
    payload: AddCommentRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_contract_with_access(db, contract_id, current_user)
    return workflow_service.add_comment(
        db, contract_id, current_user.id, payload.content, payload.comment_type
    )


@router.patch("/{contract_id}/comments/{comment_id}", response_model=CommentResponse)
def resolve_comment(
    contract_id: int,
    comment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_contract_with_access(db, contract_id, current_user)
    return workflow_service.resolve_comment(db, comment_id, current_user.id)
