"""Unit tests for app.services.auth_service"""
import pytest
from app.services import auth_service
from app.models.user import User


class TestRegisterUser:
    def test_creates_user_with_viewer_role(self, db):
        user = auth_service.register_user(db, email="test@example.com", password="pass123")
        assert user.role == "viewer"

    def test_email_stored_lowercase(self, db):
        user = auth_service.register_user(db, email="TEST@EXAMPLE.COM", password="pass")
        assert user.email == "test@example.com"

    def test_password_is_hashed(self, db):
        user = auth_service.register_user(db, email="u@x.com", password="plaintext")
        assert user.hashed_password != "plaintext"

    def test_full_name_stored(self, db):
        user = auth_service.register_user(
            db, email="a@b.com", password="x", full_name="Alice Smith"
        )
        assert user.full_name == "Alice Smith"

    def test_department_stored(self, db):
        user = auth_service.register_user(
            db, email="d@e.com", password="x", department="Finance"
        )
        assert user.department == "Finance"

    def test_user_persisted_to_db(self, db):
        auth_service.register_user(db, email="check@x.com", password="pw")
        result = db.query(User).filter(User.email == "check@x.com").first()
        assert result is not None

    def test_user_is_active_by_default(self, db):
        user = auth_service.register_user(db, email="active@x.com", password="pw")
        assert user.is_active is True


class TestAuthenticateUser:
    def test_correct_credentials_returns_user(self, db):
        auth_service.register_user(db, email="login@x.com", password="correct")
        user = auth_service.authenticate_user(db, email="login@x.com", password="correct")
        assert user is not None
        assert user.email == "login@x.com"

    def test_wrong_password_returns_none(self, db):
        auth_service.register_user(db, email="fail@x.com", password="correct")
        result = auth_service.authenticate_user(db, email="fail@x.com", password="wrong")
        assert result is None

    def test_nonexistent_email_returns_none(self, db):
        result = auth_service.authenticate_user(db, email="ghost@x.com", password="pw")
        assert result is None

    def test_email_lookup_case_insensitive(self, db):
        auth_service.register_user(db, email="upper@x.com", password="pw")
        result = auth_service.authenticate_user(db, email="UPPER@X.COM", password="pw")
        assert result is not None

    def test_inactive_user_not_authenticated(self, db):
        user = auth_service.register_user(db, email="inactive@x.com", password="pw")
        user.is_active = False
        db.commit()
        result = auth_service.authenticate_user(db, email="inactive@x.com", password="pw")
        assert result is None


class TestGetUserById:
    def test_returns_user_when_exists(self, db):
        created = auth_service.register_user(db, email="byid@x.com", password="pw")
        found = auth_service.get_user_by_id(db, created.id)
        assert found is not None
        assert found.id == created.id

    def test_returns_none_when_not_found(self, db):
        result = auth_service.get_user_by_id(db, 99999)
        assert result is None


class TestGetUserByEmail:
    def test_returns_user(self, db):
        auth_service.register_user(db, email="byemail@x.com", password="pw")
        found = auth_service.get_user_by_email(db, "byemail@x.com")
        assert found is not None

    def test_lookup_normalises_to_lower(self, db):
        auth_service.register_user(db, email="mixed@x.com", password="pw")
        found = auth_service.get_user_by_email(db, "MIXED@X.COM")
        assert found is not None

    def test_returns_none_for_missing_email(self, db):
        result = auth_service.get_user_by_email(db, "missing@x.com")
        assert result is None


class TestListUsers:
    def test_returns_tuple_of_list_and_count(self, db):
        auth_service.register_user(db, email="u1@x.com", password="pw")
        auth_service.register_user(db, email="u2@x.com", password="pw")
        users, total = auth_service.list_users(db)
        assert isinstance(users, list)
        assert total >= 2

    def test_pagination_skip(self, db):
        for i in range(5):
            auth_service.register_user(db, email=f"page{i}@x.com", password="pw")
        users_p1, _ = auth_service.list_users(db, skip=0, limit=2)
        users_p2, _ = auth_service.list_users(db, skip=2, limit=2)
        ids_p1 = {u.id for u in users_p1}
        ids_p2 = {u.id for u in users_p2}
        assert ids_p1.isdisjoint(ids_p2)

    def test_limit_respected(self, db):
        for i in range(10):
            auth_service.register_user(db, email=f"lim{i}@x.com", password="pw")
        users, _ = auth_service.list_users(db, limit=3)
        assert len(users) <= 3


class TestSearchUsers:
    def test_finds_by_email_fragment(self, db):
        auth_service.register_user(db, email="findme@x.com", password="pw")
        results = auth_service.search_users(db, "findme")
        assert any(u.email == "findme@x.com" for u in results)

    def test_finds_by_name_fragment(self, db):
        auth_service.register_user(db, email="named@x.com", password="pw", full_name="Alice Wonderland")
        results = auth_service.search_users(db, "Wonderland")
        assert any(u.full_name == "Alice Wonderland" for u in results)

    def test_empty_query_returns_results(self, db):
        auth_service.register_user(db, email="any@x.com", password="pw")
        results = auth_service.search_users(db, "")
        assert isinstance(results, list)

    def test_no_match_returns_empty(self, db):
        results = auth_service.search_users(db, "zzz_no_such_user_zzz")
        assert results == []


class TestUpdateUser:
    def test_updates_full_name(self, db):
        user = auth_service.register_user(db, email="upd@x.com", password="pw")
        updated = auth_service.update_user(db, user.id, {"full_name": "New Name"})
        assert updated.full_name == "New Name"

    def test_returns_none_for_nonexistent_id(self, db):
        result = auth_service.update_user(db, 99999, {"full_name": "X"})
        assert result is None

    def test_none_values_in_data_not_applied(self, db):
        user = auth_service.register_user(db, email="none@x.com", password="pw", full_name="Keep Me")
        auth_service.update_user(db, user.id, {"full_name": None})
        refreshed = auth_service.get_user_by_id(db, user.id)
        assert refreshed.full_name == "Keep Me"
