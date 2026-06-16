"""Unit tests for app.core.security"""
import pytest
from datetime import timedelta
from unittest.mock import patch

from jose import jwt, JWTError

from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token,
)
from app.core.config import settings


class TestHashPassword:
    def test_returns_non_empty_hash(self):
        result = hash_password("mysecret")
        assert result and isinstance(result, str)

    def test_hash_differs_from_plaintext(self):
        plain = "mysecret"
        assert hash_password(plain) != plain

    def test_two_hashes_of_same_password_differ(self):
        # bcrypt uses random salt
        h1 = hash_password("same")
        h2 = hash_password("same")
        assert h1 != h2

    def test_empty_string_can_be_hashed(self):
        result = hash_password("")
        assert result and isinstance(result, str)


class TestVerifyPassword:
    def test_correct_password_returns_true(self):
        plain = "correct_password"
        hashed = hash_password(plain)
        assert verify_password(plain, hashed) is True

    def test_wrong_password_returns_false(self):
        hashed = hash_password("correct")
        assert verify_password("wrong", hashed) is False

    def test_empty_vs_nonempty_returns_false(self):
        hashed = hash_password("nonempty")
        assert verify_password("", hashed) is False

    def test_case_sensitive(self):
        hashed = hash_password("Password")
        assert verify_password("password", hashed) is False


class TestCreateAccessToken:
    def test_returns_string(self):
        token = create_access_token({"sub": "42"})
        assert isinstance(token, str)

    def test_token_contains_sub_claim(self):
        token = create_access_token({"sub": "99"})
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        assert payload["sub"] == "99"

    def test_token_contains_exp_claim(self):
        token = create_access_token({"sub": "1"})
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        assert "exp" in payload

    def test_custom_expires_delta(self):
        token = create_access_token({"sub": "1"}, expires_delta=timedelta(minutes=5))
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        assert "exp" in payload

    def test_extra_claims_preserved(self):
        token = create_access_token({"sub": "1", "role": "admin"})
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        assert payload["role"] == "admin"

    def test_expired_token_raises_on_decode(self):
        token = create_access_token({"sub": "1"}, expires_delta=timedelta(seconds=-1))
        with pytest.raises(Exception):
            decode_access_token(token)


class TestDecodeAccessToken:
    def test_valid_token_returns_dict(self):
        token = create_access_token({"sub": "7"})
        result = decode_access_token(token)
        assert isinstance(result, dict)
        assert result["sub"] == "7"

    def test_invalid_token_raises_error(self):
        with pytest.raises(Exception):
            decode_access_token("not.a.token")

    def test_tampered_token_raises_error(self):
        token = create_access_token({"sub": "7"})
        tampered = token[:-5] + "XXXXX"
        with pytest.raises(Exception):
            decode_access_token(tampered)

    def test_wrong_secret_raises_error(self):
        wrong_token = jwt.encode({"sub": "1"}, "wrong_secret", algorithm=settings.ALGORITHM)
        with pytest.raises(Exception):
            decode_access_token(wrong_token)
