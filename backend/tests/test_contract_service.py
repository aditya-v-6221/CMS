"""Unit tests for app.services.contract_service"""
import io
import pytest
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from app.services import contract_service
from app.models.contract import Contract
from app.models.user import User
from app.core.security import hash_password


@pytest.fixture
def user(db):
    u = User(email="cs@x.com", hashed_password=hash_password("pw"), role="editor", is_active=True)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _make_upload_file(name="test.pdf", content=b"%PDF-1.4 test"):
    upload = MagicMock()
    upload.filename = name
    upload.file = io.BytesIO(content)
    return upload


class TestResolvePath:
    def test_absolute_path_returned_as_is(self):
        result = contract_service.resolve_path("/absolute/path/file.pdf")
        assert result == "/absolute/path/file.pdf"

    def test_relative_path_resolved_against_upload_dir(self, tmp_path):
        with patch.object(contract_service, "_upload_dir", return_value=tmp_path):
            result = contract_service.resolve_path("some/relative/file.pdf")
        assert result == str(tmp_path / "file.pdf")

    def test_basename_extracted_from_relative(self, tmp_path):
        with patch.object(contract_service, "_upload_dir", return_value=tmp_path):
            result = contract_service.resolve_path("nested/dir/file.pdf")
        assert "file.pdf" in result


class TestToCsvRow:
    def test_returns_list_of_strings(self, db, user):
        c = Contract(
            original_filename="c.pdf",
            file_path="/tmp/c.pdf",
            file_type="pdf",
            file_size_bytes=100,
            title="Test",
            lifecycle_status="draft",
            owner_id=user.id,
        )
        db.add(c)
        db.commit()
        row = contract_service.to_csv_row(c)
        assert isinstance(row, list)
        assert all(isinstance(v, str) for v in row)

    def test_row_has_correct_length(self, db, user):
        c = Contract(
            original_filename="c2.pdf",
            file_path="/tmp/c2.pdf",
            file_type="pdf",
            file_size_bytes=100,
            lifecycle_status="draft",
            owner_id=user.id,
        )
        db.add(c)
        db.commit()
        row = contract_service.to_csv_row(c)
        assert len(row) == len(contract_service.CSV_HEADERS)

    def test_none_fields_become_empty_strings(self, db, user):
        c = Contract(
            original_filename="c3.pdf",
            file_path="/tmp/c3.pdf",
            file_type="pdf",
            file_size_bytes=100,
            title=None,
            contract_type=None,
            lifecycle_status="draft",
            owner_id=user.id,
        )
        db.add(c)
        db.commit()
        row = contract_service.to_csv_row(c)
        assert "" in row  # None fields become ""


class TestGetContract:
    def test_returns_contract_when_exists(self, db, user):
        c = Contract(
            original_filename="g.pdf",
            file_path="/tmp/g.pdf",
            file_type="pdf",
            file_size_bytes=100,
            lifecycle_status="draft",
            owner_id=user.id,
        )
        db.add(c)
        db.commit()
        result = contract_service.get_contract(db, c.id)
        assert result is not None
        assert result.id == c.id

    def test_returns_none_when_not_found(self, db):
        result = contract_service.get_contract(db, 99999)
        assert result is None


class TestListContracts:
    @pytest.fixture(autouse=True)
    def create_contracts(self, db, user):
        contracts = [
            Contract(
                original_filename=f"c{i}.pdf",
                file_path=f"/tmp/c{i}.pdf",
                file_type="pdf",
                file_size_bytes=100,
                title=f"Contract {i}",
                lifecycle_status="draft" if i % 2 == 0 else "review",
                jurisdiction="US" if i < 3 else "EU",
                contract_type="NDA",
                counterparty_name=f"Partner{i}",
                department="Sales",
                owner_id=user.id,
            )
            for i in range(6)
        ]
        db.add_all(contracts)
        db.commit()

    def test_returns_all_without_filters(self, db):
        items, total = contract_service.list_contracts(db)
        assert total == 6

    def test_filter_by_lifecycle_status(self, db):
        items, total = contract_service.list_contracts(db, lifecycle_status="draft")
        assert all(c.lifecycle_status == "draft" for c in items)

    def test_filter_by_jurisdiction(self, db):
        items, total = contract_service.list_contracts(db, jurisdiction="EU")
        assert all(c.jurisdiction == "EU" for c in items)

    def test_filter_by_owner_id(self, db, user):
        items, total = contract_service.list_contracts(db, owner_id=user.id)
        assert all(c.owner_id == user.id for c in items)

    def test_filter_by_counterparty_partial(self, db):
        items, total = contract_service.list_contracts(db, counterparty="Partner1")
        assert len(items) >= 1

    def test_filter_by_department(self, db):
        items, total = contract_service.list_contracts(db, department="Sales")
        assert all(c.department is not None for c in items)

    def test_pagination_skip(self, db):
        p1, _ = contract_service.list_contracts(db, skip=0, limit=2)
        p2, _ = contract_service.list_contracts(db, skip=2, limit=2)
        ids1 = {c.id for c in p1}
        ids2 = {c.id for c in p2}
        assert ids1.isdisjoint(ids2)

    def test_total_count_accurate(self, db):
        _, total = contract_service.list_contracts(db)
        assert total == 6

    def test_ordered_by_created_at_desc(self, db):
        items, _ = contract_service.list_contracts(db)
        timestamps = [c.created_at for c in items]
        assert timestamps == sorted(timestamps, reverse=True)


class TestUpdateContract:
    @pytest.fixture
    def contract(self, db, user):
        c = Contract(
            original_filename="u.pdf",
            file_path="/tmp/u.pdf",
            file_type="pdf",
            file_size_bytes=100,
            title="Original",
            lifecycle_status="draft",
            owner_id=user.id,
        )
        db.add(c)
        db.commit()
        db.refresh(c)
        return c

    def test_updates_fields(self, db, user, contract):
        updated = contract_service.update_contract(
            db, contract, {"title": "Updated Title"}, user.id
        )
        assert updated.title == "Updated Title"

    def test_none_values_not_applied(self, db, user, contract):
        contract_service.update_contract(
            db, contract, {"title": None}, user.id
        )
        db.refresh(contract)
        assert contract.title == "Original"

    def test_creates_audit_log(self, db, user, contract):
        from app.models.audit_log import AuditLog
        contract_service.update_contract(db, contract, {"title": "Changed"}, user.id)
        log = db.query(AuditLog).filter(
            AuditLog.entity_type == "contract",
            AuditLog.entity_id == contract.id,
            AuditLog.action == "updated",
        ).first()
        assert log is not None


class TestDeleteContract:
    def test_removes_contract_from_db(self, db, user):
        c = Contract(
            original_filename="del.pdf",
            file_path="/tmp/del.pdf",
            file_type="pdf",
            file_size_bytes=100,
            lifecycle_status="draft",
            owner_id=user.id,
        )
        db.add(c)
        db.commit()
        contract_id = c.id
        contract_service.delete_contract(db, c, user.id)
        assert contract_service.get_contract(db, contract_id) is None

    def test_creates_audit_log(self, db, user):
        from app.models.audit_log import AuditLog
        c = Contract(
            original_filename="del2.pdf",
            file_path="/tmp/del2.pdf",
            file_type="pdf",
            file_size_bytes=100,
            lifecycle_status="draft",
            owner_id=user.id,
        )
        db.add(c)
        db.commit()
        cid = c.id
        contract_service.delete_contract(db, c, user.id)
        log = db.query(AuditLog).filter(
            AuditLog.entity_type == "contract",
            AuditLog.entity_id == cid,
            AuditLog.action == "deleted",
        ).first()
        assert log is not None


class TestCsvHeaders:
    def test_headers_match_row_count(self, db, user):
        c = Contract(
            original_filename="h.pdf",
            file_path="/tmp/h.pdf",
            file_type="pdf",
            file_size_bytes=100,
            lifecycle_status="draft",
            owner_id=user.id,
        )
        db.add(c)
        db.commit()
        row = contract_service.to_csv_row(c)
        assert len(contract_service.CSV_HEADERS) == len(row)
