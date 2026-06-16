"""Unit tests for app.core.rbac"""
import pytest
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app.core.rbac import get_contract_with_access, require_role
from app.models.user import User
from app.models.contract import Contract


def _make_user(role="viewer", user_id=1, department=None):
    u = MagicMock(spec=User)
    u.id = user_id
    u.role = role
    u.department = department
    u.is_active = True
    return u


def _make_contract(contract_id=10, owner_id=99, department=None):
    c = MagicMock(spec=Contract)
    c.id = contract_id
    c.owner_id = owner_id
    c.department = department
    return c


class TestGetContractWithAccess:
    def test_admin_gets_any_contract(self):
        db = MagicMock()
        contract = _make_contract(owner_id=999)
        db.query.return_value.filter.return_value.first.return_value = contract
        user = _make_user(role="admin", user_id=1)

        result = get_contract_with_access(db, 10, user)
        assert result is contract

    def test_owner_gets_own_contract(self):
        db = MagicMock()
        contract = _make_contract(owner_id=5)
        db.query.return_value.filter.return_value.first.return_value = contract
        user = _make_user(role="editor", user_id=5)

        result = get_contract_with_access(db, 10, user)
        assert result is contract

    def test_contract_not_found_raises_404(self):
        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = None
        user = _make_user(role="admin")

        with pytest.raises(HTTPException) as exc:
            get_contract_with_access(db, 999, user)
        assert exc.value.status_code == 404

    def test_no_access_raises_403(self):
        db = MagicMock()
        contract = _make_contract(owner_id=99, department="HR")
        user = _make_user(role="viewer", user_id=1, department="Finance")

        # First query returns the contract; subsequent queries return None/empty
        db.query.return_value.filter.return_value.first.side_effect = [
            contract,  # contract lookup
            None,      # reviewer check
            None,      # approver check
        ]

        with pytest.raises(HTTPException) as exc:
            get_contract_with_access(db, 10, user)
        assert exc.value.status_code == 403

    def test_department_match_grants_access(self):
        db = MagicMock()
        contract = _make_contract(owner_id=99, department="Legal")
        user = _make_user(role="viewer", user_id=1, department="Legal")

        db.query.return_value.filter.return_value.first.return_value = contract
        result = get_contract_with_access(db, 10, user)
        assert result is contract

    def test_department_match_case_insensitive(self):
        db = MagicMock()
        contract = _make_contract(owner_id=99, department="LEGAL")
        user = _make_user(role="viewer", user_id=1, department="legal")

        db.query.return_value.filter.return_value.first.return_value = contract
        result = get_contract_with_access(db, 10, user)
        assert result is contract

    def test_no_department_on_user_skips_dept_check(self):
        db = MagicMock()
        contract = _make_contract(owner_id=99, department="Legal")
        user = _make_user(role="viewer", user_id=1, department=None)

        db.query.return_value.filter.return_value.first.side_effect = [
            contract,
            None,
            None,
        ]

        with pytest.raises(HTTPException) as exc:
            get_contract_with_access(db, 10, user)
        assert exc.value.status_code == 403


class TestRequireRole:
    def test_matching_role_returns_user(self):
        user = _make_user(role="admin")
        dep_fn = require_role("admin")
        result = dep_fn(current_user=user)
        assert result is user

    def test_multiple_allowed_roles(self):
        user = _make_user(role="editor")
        dep_fn = require_role("editor", "admin")
        result = dep_fn(current_user=user)
        assert result is user

    def test_disallowed_role_raises_403(self):
        user = _make_user(role="viewer")
        dep_fn = require_role("admin")
        with pytest.raises(HTTPException) as exc:
            dep_fn(current_user=user)
        assert exc.value.status_code == 403

    def test_error_message_includes_role_name(self):
        user = _make_user(role="viewer")
        dep_fn = require_role("editor")
        with pytest.raises(HTTPException) as exc:
            dep_fn(current_user=user)
        assert "viewer" in exc.value.detail
