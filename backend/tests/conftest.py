"""
Shared fixtures for the CMS backend test suite.
"""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base
from app.models.user import User
from app.models.contract import Contract
from app.models.audit_log import AuditLog
from app.models.template import ContractTemplate
from app.models.version import ContractVersion, ContractChange
from app.models.workflow import ReviewAssignment, ApprovalChain, ContractComment
from app.core.security import hash_password


@pytest.fixture(scope="function")
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def admin_user(db):
    user = User(
        email="admin@example.com",
        hashed_password=hash_password("password123"),
        full_name="Admin User",
        role="admin",
        department="Legal",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture
def editor_user(db):
    user = User(
        email="editor@example.com",
        hashed_password=hash_password("password123"),
        full_name="Editor User",
        role="editor",
        department="Sales",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture
def viewer_user(db):
    user = User(
        email="viewer@example.com",
        hashed_password=hash_password("password123"),
        full_name="Viewer User",
        role="viewer",
        department="Finance",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture
def draft_contract(db, editor_user):
    contract = Contract(
        original_filename="test_contract.pdf",
        file_path="/tmp/test_contract.pdf",
        file_type="pdf",
        file_size_bytes=1024,
        title="Test Contract",
        lifecycle_status="draft",
        owner_id=editor_user.id,
    )
    db.add(contract)
    db.commit()
    db.refresh(contract)
    return contract
