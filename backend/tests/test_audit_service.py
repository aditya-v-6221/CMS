"""Unit tests for app.services.audit_service"""
import json
import pytest
from datetime import datetime, timedelta, timezone

from app.services import audit_service
from app.models.audit_log import AuditLog
from app.models.user import User
from app.core.security import hash_password


@pytest.fixture
def sample_user(db):
    u = User(email="auditor@x.com", hashed_password=hash_password("pw"), role="admin", is_active=True)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


class TestLog:
    def test_creates_audit_log_entry(self, db, sample_user):
        entry = audit_service.log(
            db,
            entity_type="contract",
            entity_id=1,
            action="created",
            user_id=sample_user.id,
        )
        db.commit()
        assert entry.id is not None

    def test_entity_type_and_id_stored(self, db):
        entry = audit_service.log(
            db, entity_type="template", entity_id=42, action="updated"
        )
        db.commit()
        assert entry.entity_type == "template"
        assert entry.entity_id == 42

    def test_previous_value_serialised_to_json(self, db):
        entry = audit_service.log(
            db,
            entity_type="contract",
            entity_id=1,
            action="updated",
            previous_value={"lifecycle_status": "draft"},
        )
        db.commit()
        assert json.loads(entry.previous_value) == {"lifecycle_status": "draft"}

    def test_new_value_serialised_to_json(self, db):
        entry = audit_service.log(
            db,
            entity_type="contract",
            entity_id=1,
            action="updated",
            new_value={"lifecycle_status": "review"},
        )
        db.commit()
        assert json.loads(entry.new_value) == {"lifecycle_status": "review"}

    def test_null_values_stored_as_none(self, db):
        entry = audit_service.log(
            db, entity_type="contract", entity_id=1, action="created"
        )
        db.commit()
        assert entry.previous_value is None
        assert entry.new_value is None

    def test_ip_and_user_agent_stored(self, db):
        entry = audit_service.log(
            db,
            entity_type="contract",
            entity_id=1,
            action="created",
            ip_address="192.168.1.1",
            user_agent="TestAgent/1.0",
        )
        db.commit()
        assert entry.ip_address == "192.168.1.1"
        assert entry.user_agent == "TestAgent/1.0"

    def test_entity_id_can_be_none(self, db):
        entry = audit_service.log(
            db, entity_type="system", entity_id=None, action="startup"
        )
        db.commit()
        assert entry.entity_id is None


class TestGetLogs:
    def test_returns_all_logs_without_filters(self, db):
        for i in range(3):
            audit_service.log(db, entity_type="contract", entity_id=i, action="created")
        db.commit()
        logs, total = audit_service.get_logs(db)
        assert total >= 3

    def test_filter_by_entity_type(self, db):
        audit_service.log(db, entity_type="contract", entity_id=1, action="created")
        audit_service.log(db, entity_type="user", entity_id=2, action="created")
        db.commit()
        logs, total = audit_service.get_logs(db, entity_type="user")
        assert all(l.entity_type == "user" for l in logs)

    def test_filter_by_entity_id(self, db):
        audit_service.log(db, entity_type="contract", entity_id=5, action="created")
        audit_service.log(db, entity_type="contract", entity_id=6, action="created")
        db.commit()
        logs, total = audit_service.get_logs(db, entity_id=5)
        assert all(l.entity_id == 5 for l in logs)

    def test_ordered_by_created_at_desc(self, db):
        for _ in range(3):
            audit_service.log(db, entity_type="contract", entity_id=1, action="x")
        db.commit()
        logs, _ = audit_service.get_logs(db, entity_type="contract")
        timestamps = [l.created_at for l in logs]
        assert timestamps == sorted(timestamps, reverse=True)

    def test_pagination_skip_and_limit(self, db):
        for i in range(10):
            audit_service.log(db, entity_type="contract", entity_id=i, action="created")
        db.commit()
        page1, _ = audit_service.get_logs(db, skip=0, limit=3)
        page2, _ = audit_service.get_logs(db, skip=3, limit=3)
        ids1 = {l.id for l in page1}
        ids2 = {l.id for l in page2}
        assert ids1.isdisjoint(ids2)

    def test_filter_by_since(self, db):
        audit_service.log(db, entity_type="contract", entity_id=1, action="old")
        db.commit()
        future = datetime.now(timezone.utc) + timedelta(days=1)
        logs, total = audit_service.get_logs(db, since=future)
        assert total == 0
