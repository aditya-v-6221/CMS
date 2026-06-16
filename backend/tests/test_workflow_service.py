"""Unit tests for app.services.workflow_service"""
import pytest
from fastapi import HTTPException

from app.services import workflow_service
from app.models.contract import Contract
from app.models.workflow import ReviewAssignment, ApprovalChain, ContractComment
from app.models.user import User
from app.core.security import hash_password


@pytest.fixture
def user(db):
    u = User(email="wf@x.com", hashed_password=hash_password("pw"), role="editor", is_active=True)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture
def admin(db):
    u = User(email="admin@x.com", hashed_password=hash_password("pw"), role="admin", is_active=True)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture
def reviewer(db):
    u = User(email="reviewer@x.com", hashed_password=hash_password("pw"), role="editor", is_active=True)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture
def draft_contract(db, user):
    c = Contract(
        original_filename="wf.pdf",
        file_path="/tmp/wf.pdf",
        file_type="pdf",
        file_size_bytes=100,
        title="WF Contract",
        lifecycle_status="draft",
        owner_id=user.id,
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return c


class TestAssertTransition:
    def test_valid_transition_does_not_raise(self, db, user, draft_contract):
        ra = ReviewAssignment(
            contract_id=draft_contract.id, reviewer_id=user.id, review_order=1
        )
        db.add(ra)
        db.commit()
        # Should not raise
        result = workflow_service.submit_for_review(db, draft_contract, user.id)
        assert result.lifecycle_status == "review"

    def test_invalid_transition_raises_422(self, db, user, draft_contract):
        with pytest.raises(HTTPException) as exc:
            workflow_service.submit_for_approval(db, draft_contract, user.id)
        assert exc.value.status_code == 422

    def test_terminated_has_no_allowed_targets(self, db, user, draft_contract):
        draft_contract.lifecycle_status = "terminated"
        db.commit()
        with pytest.raises(HTTPException) as exc:
            workflow_service._assert_transition(draft_contract, "draft")
        assert exc.value.status_code == 422

    def test_terminate_requires_admin(self, db, user, draft_contract):
        draft_contract.lifecycle_status = "executed"
        db.commit()
        with pytest.raises(HTTPException) as exc:
            workflow_service._assert_transition(draft_contract, "terminated", is_admin=False)
        assert exc.value.status_code == 403

    def test_terminate_allowed_for_admin(self, db, draft_contract):
        draft_contract.lifecycle_status = "executed"
        db.commit()
        # Should not raise
        workflow_service._assert_transition(draft_contract, "terminated", is_admin=True)


class TestSubmitForReview:
    def test_requires_at_least_one_reviewer(self, db, user, draft_contract):
        with pytest.raises(HTTPException) as exc:
            workflow_service.submit_for_review(db, draft_contract, user.id)
        assert exc.value.status_code == 422

    def test_sets_reviewers_to_pending(self, db, user, reviewer, draft_contract):
        ra = ReviewAssignment(
            contract_id=draft_contract.id, reviewer_id=reviewer.id, review_order=1, status="in_progress"
        )
        db.add(ra)
        db.commit()
        workflow_service.submit_for_review(db, draft_contract, user.id)
        db.refresh(ra)
        assert ra.status == "pending"

    def test_transitions_to_review(self, db, user, reviewer, draft_contract):
        ra = ReviewAssignment(
            contract_id=draft_contract.id, reviewer_id=reviewer.id, review_order=1
        )
        db.add(ra)
        db.commit()
        result = workflow_service.submit_for_review(db, draft_contract, user.id)
        assert result.lifecycle_status == "review"


class TestApproveRejectContract:
    @pytest.fixture
    def approval_contract(self, db, user):
        c = Contract(
            original_filename="a.pdf",
            file_path="/tmp/a.pdf",
            file_type="pdf",
            file_size_bytes=100,
            title="Approval Contract",
            lifecycle_status="approval",
            owner_id=user.id,
        )
        db.add(c)
        db.commit()
        db.refresh(c)
        return c

    def test_approve_raises_if_not_in_approval(self, db, admin, draft_contract):
        with pytest.raises(HTTPException) as exc:
            workflow_service.approve_contract(db, draft_contract, admin.id, None)
        assert exc.value.status_code == 422

    def test_approve_moves_to_pending_signature(self, db, admin, approval_contract):
        result = workflow_service.approve_contract(db, approval_contract, admin.id, "looks good")
        assert result.lifecycle_status == "pending_signature"

    def test_reject_raises_if_not_in_approval(self, db, admin, draft_contract):
        with pytest.raises(HTTPException) as exc:
            workflow_service.reject_contract(db, draft_contract, admin.id, None)
        assert exc.value.status_code == 422

    def test_reject_moves_to_draft(self, db, admin, approval_contract):
        result = workflow_service.reject_contract(db, approval_contract, admin.id, "needs work")
        assert result.lifecycle_status == "draft"


class TestRecordReviewDecision:
    @pytest.fixture
    def review_contract(self, db, user):
        c = Contract(
            original_filename="r.pdf",
            file_path="/tmp/r.pdf",
            file_type="pdf",
            file_size_bytes=100,
            title="Review Contract",
            lifecycle_status="review",
            owner_id=user.id,
        )
        db.add(c)
        db.commit()
        db.refresh(c)
        return c

    def test_non_reviewer_raises_403(self, db, reviewer, review_contract):
        with pytest.raises(HTTPException) as exc:
            workflow_service.record_review_decision(
                db, review_contract, reviewer.id, "approved", None
            )
        assert exc.value.status_code == 403

    def test_invalid_decision_raises_422(self, db, reviewer, review_contract):
        ra = ReviewAssignment(
            contract_id=review_contract.id, reviewer_id=reviewer.id, review_order=1
        )
        db.add(ra)
        db.commit()
        with pytest.raises(HTTPException) as exc:
            workflow_service.record_review_decision(
                db, review_contract, reviewer.id, "maybe", None
            )
        assert exc.value.status_code == 422

    def test_rejection_moves_to_draft(self, db, reviewer, review_contract):
        ra = ReviewAssignment(
            contract_id=review_contract.id, reviewer_id=reviewer.id, review_order=1
        )
        db.add(ra)
        db.commit()
        result = workflow_service.record_review_decision(
            db, review_contract, reviewer.id, "rejected", "not good"
        )
        assert result.lifecycle_status == "draft"

    def test_all_approved_advances_to_approval(self, db, reviewer, review_contract):
        ra = ReviewAssignment(
            contract_id=review_contract.id, reviewer_id=reviewer.id, review_order=1
        )
        db.add(ra)
        db.commit()
        result = workflow_service.record_review_decision(
            db, review_contract, reviewer.id, "approved", None
        )
        assert result.lifecycle_status == "approval"

    def test_partial_approval_stays_in_review(self, db, reviewer, review_contract):
        u2 = User(email="r2@x.com", hashed_password=hash_password("pw"), role="editor", is_active=True)
        db.add(u2)
        db.commit()
        db.refresh(u2)
        ra1 = ReviewAssignment(
            contract_id=review_contract.id, reviewer_id=reviewer.id, review_order=1
        )
        ra2 = ReviewAssignment(
            contract_id=review_contract.id, reviewer_id=u2.id, review_order=1
        )
        db.add_all([ra1, ra2])
        db.commit()
        result = workflow_service.record_review_decision(
            db, review_contract, reviewer.id, "approved", None
        )
        assert result.lifecycle_status == "review"


class TestAssignReviewers:
    def test_assigns_reviewer(self, db, user, reviewer, draft_contract):
        results = workflow_service.assign_reviewers(
            db, draft_contract, [{"user_id": reviewer.id, "review_order": 1}], user.id
        )
        assert len(results) == 1
        assert results[0].reviewer_id == reviewer.id

    def test_duplicate_assignment_updates_order(self, db, user, reviewer, draft_contract):
        workflow_service.assign_reviewers(
            db, draft_contract, [{"user_id": reviewer.id, "review_order": 1}], user.id
        )
        workflow_service.assign_reviewers(
            db, draft_contract, [{"user_id": reviewer.id, "review_order": 2}], user.id
        )
        ra = db.query(ReviewAssignment).filter(
            ReviewAssignment.contract_id == draft_contract.id
        ).first()
        assert ra.review_order == 2

    def test_raises_if_contract_not_in_draft_or_review(self, db, user, reviewer, draft_contract):
        draft_contract.lifecycle_status = "approval"
        db.commit()
        with pytest.raises(HTTPException) as exc:
            workflow_service.assign_reviewers(
                db, draft_contract, [{"user_id": reviewer.id}], user.id
            )
        assert exc.value.status_code == 422


class TestRemoveReviewer:
    def test_removes_assigned_reviewer(self, db, user, reviewer, draft_contract):
        ra = ReviewAssignment(
            contract_id=draft_contract.id, reviewer_id=reviewer.id, review_order=1
        )
        db.add(ra)
        db.commit()
        workflow_service.remove_reviewer(db, draft_contract, reviewer.id, user.id)
        remaining = db.query(ReviewAssignment).filter(
            ReviewAssignment.contract_id == draft_contract.id
        ).all()
        assert len(remaining) == 0

    def test_raises_404_if_not_assigned(self, db, user, reviewer, draft_contract):
        with pytest.raises(HTTPException) as exc:
            workflow_service.remove_reviewer(db, draft_contract, reviewer.id, user.id)
        assert exc.value.status_code == 404


class TestComments:
    def test_add_comment(self, db, user, draft_contract):
        comment = workflow_service.add_comment(
            db, draft_contract.id, user.id, "This needs review", "general"
        )
        assert comment.content == "This needs review"
        assert comment.comment_type == "general"
        assert comment.is_resolved is False

    def test_resolve_comment(self, db, user, draft_contract):
        comment = workflow_service.add_comment(db, draft_contract.id, user.id, "test", "general")
        resolved = workflow_service.resolve_comment(db, comment.id, user.id)
        assert resolved.is_resolved is True

    def test_resolve_nonexistent_comment_raises_404(self, db, user):
        with pytest.raises(HTTPException) as exc:
            workflow_service.resolve_comment(db, 99999, user.id)
        assert exc.value.status_code == 404

    def test_get_comments_returns_list(self, db, user, draft_contract):
        workflow_service.add_comment(db, draft_contract.id, user.id, "comment 1", "general")
        workflow_service.add_comment(db, draft_contract.id, user.id, "comment 2", "review_note")
        comments = workflow_service.get_comments(db, draft_contract.id)
        assert len(comments) == 2


class TestLifecycleTransitions:
    def test_mark_executed(self, db, user):
        c = Contract(
            original_filename="e.pdf",
            file_path="/tmp/e.pdf",
            file_type="pdf",
            file_size_bytes=100,
            lifecycle_status="pending_signature",
            owner_id=user.id,
        )
        db.add(c)
        db.commit()
        result = workflow_service.mark_executed(db, c, user.id)
        assert result.lifecycle_status == "executed"

    def test_mark_expired(self, db, user):
        c = Contract(
            original_filename="exp.pdf",
            file_path="/tmp/exp.pdf",
            file_type="pdf",
            file_size_bytes=100,
            lifecycle_status="executed",
            owner_id=user.id,
        )
        db.add(c)
        db.commit()
        result = workflow_service.mark_expired(db, c, user.id)
        assert result.lifecycle_status == "expired"

    def test_terminate_from_executed(self, db, user):
        c = Contract(
            original_filename="t.pdf",
            file_path="/tmp/t.pdf",
            file_type="pdf",
            file_size_bytes=100,
            lifecycle_status="executed",
            owner_id=user.id,
        )
        db.add(c)
        db.commit()
        result = workflow_service.terminate(db, c, user.id)
        assert result.lifecycle_status == "terminated"
