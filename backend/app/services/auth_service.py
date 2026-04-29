from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models.user import User


def register_user(
    db: Session,
    email: str,
    password: str,
    full_name: str | None = None,
    department: str | None = None,
) -> User:
    user = User(
        email=email.lower(),
        hashed_password=hash_password(password),
        full_name=full_name,
        department=department,
        role="viewer",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(db: Session, email: str, password: str) -> User | None:
    user = (
        db.query(User)
        .filter(User.email == email.lower(), User.is_active.is_(True))
        .first()
    )
    if not user or not verify_password(password, user.hashed_password):
        return None
    return user


def get_user_by_id(db: Session, user_id: int) -> User | None:
    return db.query(User).filter(User.id == user_id).first()


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.query(User).filter(User.email == email.lower()).first()


def list_users(db: Session, skip: int = 0, limit: int = 50) -> tuple[list[User], int]:
    q = db.query(User)
    total = q.count()
    return q.offset(skip).limit(limit).all(), total


def search_users(db: Session, q: str) -> list[User]:
    pattern = f"%{q}%"
    return (
        db.query(User)
        .filter(User.email.ilike(pattern) | User.full_name.ilike(pattern))
        .limit(20)
        .all()
    )


def update_user(db: Session, user_id: int, data: dict) -> User | None:
    user = get_user_by_id(db, user_id)
    if not user:
        return None
    for key, value in data.items():
        if value is not None:
            setattr(user, key, value)
    db.commit()
    db.refresh(user)
    return user
