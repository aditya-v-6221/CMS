"""Unit tests for app.services.jurisdiction_service"""
import pytest
from unittest.mock import MagicMock
from fastapi import HTTPException

from app.services import jurisdiction_service
from app.models.contract import Contract


def _make_contract(**kwargs):
    c = MagicMock(spec=Contract)
    c.jurisdiction = kwargs.get("jurisdiction")
    c.data_region = kwargs.get("data_region")
    c.governing_law = kwargs.get("governing_law")
    c.counterparty_email = kwargs.get("counterparty_email")
    c.esign_provider = kwargs.get("esign_provider")
    return c


class TestGetEsignProvider:
    def test_in_jurisdiction_returns_leegality(self):
        c = _make_contract(jurisdiction="IN")
        assert jurisdiction_service.get_esign_provider(c) == "leegality"

    def test_us_jurisdiction_returns_docusign(self):
        c = _make_contract(jurisdiction="US")
        assert jurisdiction_service.get_esign_provider(c) == "docusign"

    def test_eu_jurisdiction_returns_docusign(self):
        c = _make_contract(jurisdiction="EU")
        assert jurisdiction_service.get_esign_provider(c) == "docusign"

    def test_none_jurisdiction_returns_docusign(self):
        c = _make_contract(jurisdiction=None)
        assert jurisdiction_service.get_esign_provider(c) == "docusign"

    def test_global_jurisdiction_returns_docusign(self):
        c = _make_contract(jurisdiction="GLOBAL")
        assert jurisdiction_service.get_esign_provider(c) == "docusign"

    def test_apac_jurisdiction_returns_docusign(self):
        c = _make_contract(jurisdiction="APAC")
        assert jurisdiction_service.get_esign_provider(c) == "docusign"


class TestGetDataRegion:
    @pytest.mark.parametrize("jurisdiction,expected_region", [
        ("IN", "ap-south-1"),
        ("EU", "eu-west-1"),
        ("US", "us-east-1"),
        ("APAC", "ap-southeast-1"),
        ("GLOBAL", "us-east-1"),
    ])
    def test_known_jurisdictions(self, jurisdiction, expected_region):
        assert jurisdiction_service.get_data_region(jurisdiction) == expected_region

    def test_none_defaults_to_us_east_1(self):
        assert jurisdiction_service.get_data_region(None) == "us-east-1"

    def test_unknown_value_defaults_to_us_east_1(self):
        assert jurisdiction_service.get_data_region("UNKNOWN") == "us-east-1"


class TestValidateJurisdiction:
    @pytest.mark.parametrize("valid_jur", ["IN", "EU", "US", "APAC", "GLOBAL"])
    def test_valid_values_return_value(self, valid_jur):
        result = jurisdiction_service.validate_jurisdiction(valid_jur)
        assert result == valid_jur

    def test_invalid_value_raises_value_error(self):
        with pytest.raises(ValueError):
            jurisdiction_service.validate_jurisdiction("MARS")

    def test_empty_string_raises_value_error(self):
        with pytest.raises(ValueError):
            jurisdiction_service.validate_jurisdiction("")

    def test_lowercase_raises_value_error(self):
        with pytest.raises(ValueError):
            jurisdiction_service.validate_jurisdiction("in")


class TestEnrichContractRegion:
    def test_sets_data_region_from_jurisdiction(self):
        c = _make_contract(jurisdiction="EU", data_region=None)
        jurisdiction_service.enrich_contract_region(c)
        assert c.data_region == "eu-west-1"

    def test_does_not_overwrite_existing_data_region(self):
        c = _make_contract(jurisdiction="EU", data_region="custom-region")
        jurisdiction_service.enrich_contract_region(c)
        assert c.data_region == "custom-region"

    def test_no_jurisdiction_does_not_set_region(self):
        c = _make_contract(jurisdiction=None, data_region=None)
        jurisdiction_service.enrich_contract_region(c)
        assert c.data_region is None


class TestValidateJurisdictionRules:
    def test_no_jurisdiction_raises_422(self):
        c = _make_contract(jurisdiction=None, counterparty_email="cp@x.com")
        with pytest.raises(HTTPException) as exc:
            jurisdiction_service.validate_jurisdiction_rules(c)
        assert exc.value.status_code == 422

    def test_eu_without_data_region_raises_422(self):
        c = _make_contract(
            jurisdiction="EU",
            data_region=None,
            governing_law="EU Law",
            counterparty_email="cp@x.com",
        )
        with pytest.raises(HTTPException) as exc:
            jurisdiction_service.validate_jurisdiction_rules(c)
        assert exc.value.status_code == 422
        assert any("data_region" in e for e in exc.value.detail)

    def test_eu_without_governing_law_raises_422(self):
        c = _make_contract(
            jurisdiction="EU",
            data_region="eu-west-1",
            governing_law=None,
            counterparty_email="cp@x.com",
        )
        with pytest.raises(HTTPException) as exc:
            jurisdiction_service.validate_jurisdiction_rules(c)
        assert exc.value.status_code == 422
        assert any("governing_law" in e for e in exc.value.detail)

    def test_no_counterparty_email_raises_422(self):
        c = _make_contract(jurisdiction="US", counterparty_email=None)
        with pytest.raises(HTTPException) as exc:
            jurisdiction_service.validate_jurisdiction_rules(c)
        assert exc.value.status_code == 422

    def test_wrong_provider_raises_422(self):
        c = _make_contract(
            jurisdiction="IN",
            counterparty_email="cp@x.com",
            esign_provider="docusign",
        )
        with pytest.raises(HTTPException) as exc:
            jurisdiction_service.validate_jurisdiction_rules(c)
        assert exc.value.status_code == 422
        assert any("leegality" in e for e in exc.value.detail)

    def test_valid_us_contract_passes(self):
        c = _make_contract(
            jurisdiction="US",
            counterparty_email="cp@x.com",
            esign_provider=None,
            data_region=None,
            governing_law=None,
        )
        # Should not raise
        jurisdiction_service.validate_jurisdiction_rules(c)

    def test_multiple_violations_collected(self):
        c = _make_contract(jurisdiction=None, counterparty_email=None)
        with pytest.raises(HTTPException) as exc:
            jurisdiction_service.validate_jurisdiction_rules(c)
        assert len(exc.value.detail) >= 2
