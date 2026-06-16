"""Unit tests for app.utils.enums"""
import pytest
from app.utils import enums


class TestRoles:
    def test_contains_viewer(self):
        assert "viewer" in enums.ROLES

    def test_contains_editor(self):
        assert "editor" in enums.ROLES

    def test_contains_admin(self):
        assert "admin" in enums.ROLES

    def test_is_tuple(self):
        assert isinstance(enums.ROLES, tuple)

    def test_exact_count(self):
        assert len(enums.ROLES) == 3


class TestLifecycleStatuses:
    @pytest.mark.parametrize("status", [
        "draft", "review", "approval", "pending_signature",
        "executed", "expired", "terminated"
    ])
    def test_all_statuses_present(self, status):
        assert status in enums.LIFECYCLE_STATUSES

    def test_is_tuple(self):
        assert isinstance(enums.LIFECYCLE_STATUSES, tuple)

    def test_exact_count(self):
        assert len(enums.LIFECYCLE_STATUSES) == 7


class TestJurisdictions:
    @pytest.mark.parametrize("jur", ["IN", "EU", "US", "APAC", "GLOBAL"])
    def test_all_jurisdictions_present(self, jur):
        assert jur in enums.JURISDICTIONS

    def test_is_tuple(self):
        assert isinstance(enums.JURISDICTIONS, tuple)

    def test_exact_count(self):
        assert len(enums.JURISDICTIONS) == 5


class TestContractTypes:
    @pytest.mark.parametrize("ctype", [
        "NDA", "MSA", "SLA", "SOW", "Employment", "Vendor", "Partnership", "Other"
    ])
    def test_all_types_present(self, ctype):
        assert ctype in enums.CONTRACT_TYPES

    def test_is_tuple(self):
        assert isinstance(enums.CONTRACT_TYPES, tuple)


class TestEsignProviders:
    def test_leegality_present(self):
        assert "leegality" in enums.ESIGN_PROVIDERS

    def test_docusign_present(self):
        assert "docusign" in enums.ESIGN_PROVIDERS

    def test_is_tuple(self):
        assert isinstance(enums.ESIGN_PROVIDERS, tuple)


class TestEsignStatuses:
    @pytest.mark.parametrize("status", ["sent", "viewed", "signed", "declined"])
    def test_all_statuses_present(self, status):
        assert status in enums.ESIGN_STATUSES


class TestCommentTypes:
    @pytest.mark.parametrize("ctype", ["general", "review_note", "approval_note"])
    def test_all_types_present(self, ctype):
        assert ctype in enums.COMMENT_TYPES


class TestReviewStatuses:
    @pytest.mark.parametrize("status", ["pending", "in_progress", "approved", "rejected"])
    def test_all_statuses_present(self, status):
        assert status in enums.REVIEW_STATUSES


class TestApprovalStatuses:
    @pytest.mark.parametrize("status", ["pending", "approved", "rejected"])
    def test_all_statuses_present(self, status):
        assert status in enums.APPROVAL_STATUSES


class TestAccessTypes:
    def test_view_present(self):
        assert "view" in enums.ACCESS_TYPES

    def test_sign_present(self):
        assert "sign" in enums.ACCESS_TYPES


class TestFileTypes:
    def test_pdf_present(self):
        assert "pdf" in enums.FILE_TYPES

    def test_docx_present(self):
        assert "docx" in enums.FILE_TYPES
