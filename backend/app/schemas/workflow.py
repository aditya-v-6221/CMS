from datetime import datetime

from pydantic import BaseModel


class ReviewerAssignItem(BaseModel):
    user_id: int
    review_order: int = 1


class AssignReviewersRequest(BaseModel):
    assignments: list[ReviewerAssignItem]


class ReviewDecisionRequest(BaseModel):
    decision: str          # "approved" | "rejected"
    comment: str | None = None


class ApprovalDecisionRequest(BaseModel):
    comment: str | None = None


class AddCommentRequest(BaseModel):
    content: str
    comment_type: str = "general"


class ReviewAssignmentResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    contract_id: int
    reviewer_id: int
    review_order: int
    status: str
    comments: str | None
    reviewed_at: datetime | None
    created_at: datetime


class CommentResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    contract_id: int
    user_id: int
    user_name: str | None = None
    content: str
    comment_type: str
    is_resolved: bool
    created_at: datetime


class LifecycleHistoryEntry(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    action: str
    user_id: int | None
    new_value: str | None
    previous_value: str | None
    created_at: datetime
