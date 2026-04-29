# Import all models here so Alembic's env.py picks them up via Base.metadata
from app.models.user import User  # noqa: F401
from app.models.contract import Contract  # noqa: F401
from app.models.audit_log import AuditLog  # noqa: F401
from app.models.template import ContractTemplate  # noqa: F401
from app.models.workflow import ReviewAssignment, ApprovalChain, ContractComment  # noqa: F401
from app.models.external_access import ExternalAccessToken  # noqa: F401
from app.models.version import ContractVersion, ContractChange  # noqa: F401

__all__ = [
    "User",
    "Contract",
    "AuditLog",
    "ContractTemplate",
    "ReviewAssignment",
    "ApprovalChain",
    "ContractComment",
    "ExternalAccessToken",
    "ContractVersion",
    "ContractChange",
]
