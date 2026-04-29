"""
Jurisdiction service — provider routing and data residency rules.

Rules:
  - jurisdiction == "IN"   → Leegality
  - jurisdiction == anything else (or None) → DocuSign
  - data_region is derived from jurisdiction if not explicitly set
"""

from fastapi import HTTPException
from app.models.contract import Contract
from app.utils.enums import JURISDICTIONS

# Maps jurisdiction → default data storage region label
_DATA_REGION_MAP: dict[str, str] = {
    "IN":     "ap-south-1",   # AWS Mumbai
    "EU":     "eu-west-1",    # AWS Ireland (GDPR)
    "US":     "us-east-1",    # AWS N. Virginia
    "APAC":   "ap-southeast-1",
    "GLOBAL": "us-east-1",
}


def get_esign_provider(contract: Contract) -> str:
    """Return 'leegality' for IN contracts, 'docusign' for everything else."""
    if contract.jurisdiction == "IN":
        return "leegality"
    return "docusign"


def get_data_region(jurisdiction: str | None) -> str:
    """Return the storage region label for a given jurisdiction."""
    return _DATA_REGION_MAP.get(jurisdiction or "GLOBAL", "us-east-1")


def validate_jurisdiction(value: str) -> str:
    """Raise ValueError if value is not in the controlled vocabulary."""
    if value not in JURISDICTIONS:
        raise ValueError(f"jurisdiction must be one of {JURISDICTIONS}")
    return value


def enrich_contract_region(contract: Contract) -> None:
    """
    If data_region is not set on the contract, derive and apply it from jurisdiction.
    Caller is responsible for committing.
    """
    if not contract.data_region and contract.jurisdiction:
        contract.data_region = get_data_region(contract.jurisdiction)


def validate_jurisdiction_rules(contract: Contract) -> None:
    """
    Enforce all jurisdiction rules before sending for eSign.
    Raises 422 with a collected list of violations.
    """
    errors: list[str] = []

    if not contract.jurisdiction:
        errors.append("Contract must have a jurisdiction set before sending for eSign.")

    if contract.jurisdiction == "EU":
        if not contract.data_region:
            errors.append("EU contracts require an explicit data_region (GDPR compliance).")
        if not contract.governing_law:
            errors.append("EU contracts require governing_law to be specified.")

    if not contract.counterparty_email:
        errors.append("counterparty_email is required to send for eSign.")

    # eSign provider must match jurisdiction routing
    if contract.esign_provider:
        expected = get_esign_provider(contract)
        if contract.esign_provider != expected:
            errors.append(
                f"Jurisdiction '{contract.jurisdiction}' requires provider '{expected}', "
                f"but '{contract.esign_provider}' is already set on this contract."
            )

    if errors:
        raise HTTPException(status_code=422, detail=errors)
