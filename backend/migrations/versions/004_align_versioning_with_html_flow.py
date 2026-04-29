"""Align contract versioning with HTML review flow

Revision ID: 004
Revises: 003
Create Date: 2026-04-23
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("contracts", sa.Column("original_pdf_url", sa.String(), nullable=True))
    op.add_column("contracts", sa.Column("current_version_id", sa.Integer(), nullable=True))
    op.create_index("ix_contracts_current_version_id", "contracts", ["current_version_id"], unique=False)

    op.add_column("contract_versions", sa.Column("rendered_pdf_path", sa.String(), nullable=True))

    op.add_column("contract_changes", sa.Column("version_id", sa.Integer(), nullable=True))
    op.add_column("contract_changes", sa.Column("field_path", sa.String(), nullable=True))
    op.create_index("ix_contract_changes_version_id", "contract_changes", ["version_id"], unique=False)
    op.create_index("ix_contract_changes_field_path", "contract_changes", ["field_path"], unique=False)

    op.execute("UPDATE contracts SET original_pdf_url = file_path WHERE file_type = 'pdf' AND original_pdf_url IS NULL")
    op.execute("UPDATE contract_changes SET version_id = from_version_id WHERE version_id IS NULL")
    op.execute("UPDATE contract_changes SET field_path = 'block_' || para_index WHERE field_path IS NULL")


def downgrade() -> None:
    op.drop_index("ix_contract_changes_field_path", table_name="contract_changes")
    op.drop_index("ix_contract_changes_version_id", table_name="contract_changes")
    op.drop_column("contract_changes", "field_path")
    op.drop_column("contract_changes", "version_id")

    op.drop_column("contract_versions", "rendered_pdf_path")

    op.drop_index("ix_contracts_current_version_id", table_name="contracts")
    op.drop_column("contracts", "current_version_id")
    op.drop_column("contracts", "original_pdf_url")
