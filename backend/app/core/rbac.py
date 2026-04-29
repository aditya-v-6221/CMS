from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db import get_db
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
        user_id = payload.get("sub")
        if user_id is None:
            raise exc
    except JWTError:
        raise exc

    user = db.query(User).filter(User.id == int(user_id), User.is_active.is_(True)).first()
    if user is None:
        raise exc
    return user


def require_role(*roles: str):
    """Dependency factory — raises 403 if current user's role is not in the allowed list."""
    def _dep(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role}' is not permitted for this action.",
            )
        return current_user
    return _dep


def get_contract_with_access(db: Session, contract_id: int, current_user: User):
    """
    Returns the contract if the user has access via any of these grants (in priority order):
      1. admin          — any contract
      2. owner          — own contracts
      3. department     — contract's department matches user's department
      4. reviewer       — assigned as a reviewer
      5. approver       — assigned as an approver
    Raises 404 if not found, 403 if no grant matches.
    """
    from app.models.contract import Contract
    from app.models.workflow import ApprovalChain, ReviewAssignment

    contract = db.query(Contract).filter(Contract.id == contract_id).first()
    if not contract:
        raise HTTPException(status_code=404, detail="Contract not found")

    # 1. Admin: unrestricted
    if current_user.role == "admin":
        return contract

    # 2. Owner
    if contract.owner_id == current_user.id:
        return contract

    # 3. Department-level access (both must have a department set)
    if (
        current_user.department
        and contract.department
        and current_user.department.lower() == contract.department.lower()
    ):
        return contract

    # 4. Assigned reviewer
    is_reviewer = db.query(ReviewAssignment).filter(
        ReviewAssignment.contract_id == contract_id,
        ReviewAssignment.reviewer_id == current_user.id,
    ).first()
    if is_reviewer:
        return contract

    # 5. Assigned approver
    is_approver = db.query(ApprovalChain).filter(
        ApprovalChain.contract_id == contract_id,
        ApprovalChain.approver_id == current_user.id,
    ).first()
    if is_approver:
        return contract

    raise HTTPException(
        status_code=403,
        detail="Access denied — you must be the owner, in the same department, or assigned as a reviewer/approver.",
    )


# Convenience aliases
require_editor_or_above = require_role("editor", "admin")
require_admin = require_role("admin")
