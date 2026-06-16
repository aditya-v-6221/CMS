"""Unit tests for app.services.template_service"""
import pytest
from fastapi import HTTPException
from unittest.mock import patch

from app.services import template_service
from app.models.template import ContractTemplate
from app.models.user import User
from app.core.security import hash_password


@pytest.fixture
def user(db):
    u = User(email="tpl@x.com", hashed_password=hash_password("pw"), role="admin", is_active=True)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture
def active_template(db, user):
    tpl = template_service.create_template(
        db,
        title="NDA Template",
        content="This NDA is between {{counterparty_name}} and the Company.",
        contract_type="NDA",
        jurisdiction="US",
        created_by=user.id,
    )
    return tpl


class TestTagsToStr:
    def test_list_becomes_json_string(self):
        result = template_service._tags_to_str(["nda", "legal"])
        assert result == '["nda", "legal"]'

    def test_none_returns_none(self):
        result = template_service._tags_to_str(None)
        assert result is None

    def test_empty_list_returns_empty_json(self):
        result = template_service._tags_to_str([])
        assert result == "[]"


class TestSubstitutePlaceholders:
    def test_replaces_placeholder(self):
        result = template_service._substitute_placeholders(
            "Hello {{name}}!", {"name": "Alice"}
        )
        assert result == "Hello Alice!"

    def test_multiple_placeholders(self):
        result = template_service._substitute_placeholders(
            "{{greeting}}, {{name}}!", {"greeting": "Hi", "name": "Bob"}
        )
        assert result == "Hi, Bob!"

    def test_missing_key_leaves_placeholder_intact(self):
        result = template_service._substitute_placeholders(
            "Hello {{unknown}}!", {}
        )
        assert "{{unknown}}" in result

    def test_empty_subs_dict_leaves_content_unchanged(self):
        content = "No placeholders here"
        result = template_service._substitute_placeholders(content, {})
        assert result == content

    def test_whitespace_around_key_handled(self):
        result = template_service._substitute_placeholders(
            "Hello {{ name }}!", {"name": "Alice"}
        )
        assert result == "Hello Alice!"


class TestCreateTemplate:
    def test_creates_template(self, db, user):
        tpl = template_service.create_template(
            db, title="My Template", content="Some content", created_by=user.id
        )
        assert tpl.id is not None
        assert tpl.title == "My Template"

    def test_title_stripped(self, db, user):
        tpl = template_service.create_template(
            db, title="  Padded Title  ", created_by=user.id
        )
        assert tpl.title == "Padded Title"

    def test_is_active_true_by_default(self, db, user):
        tpl = template_service.create_template(db, title="T", created_by=user.id)
        assert tpl.is_active is True

    def test_tags_stored_as_json(self, db, user):
        import json
        tpl = template_service.create_template(
            db, title="Tagged", tags=["legal", "nda"], created_by=user.id
        )
        assert json.loads(tpl.tags) == ["legal", "nda"]

    def test_audit_log_created(self, db, user):
        from app.models.audit_log import AuditLog
        tpl = template_service.create_template(db, title="Audit Test", created_by=user.id)
        log = db.query(AuditLog).filter(
            AuditLog.entity_type == "template",
            AuditLog.entity_id == tpl.id,
            AuditLog.action == "created",
        ).first()
        assert log is not None


class TestGetTemplate:
    def test_returns_template_when_exists(self, db, active_template):
        result = template_service.get_template(db, active_template.id)
        assert result is not None
        assert result.id == active_template.id

    def test_returns_none_when_not_found(self, db):
        result = template_service.get_template(db, 99999)
        assert result is None


class TestListTemplates:
    def test_returns_only_active_by_default(self, db, user, active_template):
        inactive = template_service.create_template(db, title="Inactive", created_by=user.id)
        template_service.deactivate_template(db, inactive, user.id)
        templates, total = template_service.list_templates(db)
        assert all(t.is_active for t in templates)

    def test_include_inactive(self, db, user, active_template):
        inactive = template_service.create_template(db, title="Inactive2", created_by=user.id)
        template_service.deactivate_template(db, inactive, user.id)
        templates, total = template_service.list_templates(db, active_only=False)
        assert any(not t.is_active for t in templates)

    def test_filter_by_contract_type(self, db, user, active_template):
        template_service.create_template(
            db, title="MSA Template", contract_type="MSA", created_by=user.id
        )
        templates, _ = template_service.list_templates(db, contract_type="NDA")
        assert all(t.contract_type == "NDA" for t in templates)

    def test_filter_by_jurisdiction(self, db, user, active_template):
        template_service.create_template(
            db, title="EU NDA", jurisdiction="EU", created_by=user.id
        )
        templates, _ = template_service.list_templates(db, jurisdiction="US")
        assert all(t.jurisdiction == "US" for t in templates)

    def test_pagination(self, db, user):
        for i in range(5):
            template_service.create_template(db, title=f"T{i}", created_by=user.id)
        page1, _ = template_service.list_templates(db, skip=0, limit=2)
        page2, _ = template_service.list_templates(db, skip=2, limit=2)
        assert len(page1) <= 2
        ids1 = {t.id for t in page1}
        ids2 = {t.id for t in page2}
        assert ids1.isdisjoint(ids2)


class TestUpdateTemplate:
    def test_updates_title(self, db, user, active_template):
        updated = template_service.update_template(
            db, active_template, {"title": "New Title"}, user.id
        )
        assert updated.title == "New Title"

    def test_updates_tags_via_json(self, db, user, active_template):
        import json
        updated = template_service.update_template(
            db, active_template, {"tags": ["updated"]}, user.id
        )
        assert json.loads(updated.tags) == ["updated"]

    def test_ignores_unknown_keys(self, db, user, active_template):
        # Should not raise even with unknown keys
        original_title = active_template.title
        updated = template_service.update_template(
            db, active_template, {"nonexistent_field": "value"}, user.id
        )
        assert updated.title == original_title


class TestDeactivateTemplate:
    def test_sets_is_active_false(self, db, user, active_template):
        result = template_service.deactivate_template(db, active_template, user.id)
        assert result.is_active is False

    def test_audit_log_created(self, db, user, active_template):
        from app.models.audit_log import AuditLog
        template_service.deactivate_template(db, active_template, user.id)
        log = db.query(AuditLog).filter(
            AuditLog.entity_type == "template",
            AuditLog.entity_id == active_template.id,
            AuditLog.action == "deactivated",
        ).first()
        assert log is not None


class TestCreateContractFromTemplate:
    def test_raises_404_for_missing_template(self, db, user):
        with pytest.raises(HTTPException) as exc:
            template_service.create_contract_from_template(
                db, template_id=99999, owner_id=user.id
            )
        assert exc.value.status_code == 404

    def test_raises_422_for_inactive_template(self, db, user, active_template):
        template_service.deactivate_template(db, active_template, user.id)
        with pytest.raises(HTTPException) as exc:
            template_service.create_contract_from_template(
                db, template_id=active_template.id, owner_id=user.id
            )
        assert exc.value.status_code == 422

    def test_creates_contract_with_substituted_content(self, db, user, active_template):
        contract = template_service.create_contract_from_template(
            db,
            template_id=active_template.id,
            owner_id=user.id,
            counterparty_name="Beta Corp",
        )
        assert contract.id is not None
        assert contract.lifecycle_status == "draft"
        assert "Beta Corp" in (contract.reviewed_content or "")

    def test_inherits_title_from_template_if_not_specified(self, db, user, active_template):
        contract = template_service.create_contract_from_template(
            db, template_id=active_template.id, owner_id=user.id
        )
        assert contract.title == active_template.title

    def test_custom_title_overrides_template(self, db, user, active_template):
        contract = template_service.create_contract_from_template(
            db,
            template_id=active_template.id,
            owner_id=user.id,
            title="Custom Title",
        )
        assert contract.title == "Custom Title"

    def test_template_id_set_on_contract(self, db, user, active_template):
        contract = template_service.create_contract_from_template(
            db, template_id=active_template.id, owner_id=user.id
        )
        assert contract.template_id == active_template.id

    def test_raises_422_for_template_with_no_content_or_file(self, db, user):
        empty_tpl = template_service.create_template(
            db, title="Empty", content=None, file_path=None, created_by=user.id
        )
        with pytest.raises(HTTPException) as exc:
            template_service.create_contract_from_template(
                db, template_id=empty_tpl.id, owner_id=user.id
            )
        assert exc.value.status_code == 422
