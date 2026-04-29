"""Drop and recreate versioning tables with final clean schema

SQLite cannot ALTER COLUMN or DROP NOT NULL, so the only way to remove the
legacy contract_id / from_version_id / para_index NOT NULL columns (added in
003 before the schema was finalised) is to drop and recreate the tables.

Tables are empty in every environment — they were just created.

Revision ID: 005
Revises: 004
Create Date: 2026-04-23
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_table("contract_changes")
    op.drop_table("contract_versions")

    op.create_table(
        "contract_versions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("contract_id", sa.Integer,
                  sa.ForeignKey("contracts.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("version_number", sa.Integer, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("status", sa.String, nullable=False, server_default="draft"),
        sa.Column("rendered_pdf_path", sa.String, nullable=True),
        sa.Column("created_by", sa.Integer,
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "contract_changes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("version_id", sa.Integer,
                  sa.ForeignKey("contract_versions.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("field_path", sa.String, nullable=False, index=True),
        sa.Column("original_text", sa.Text, nullable=False),
        sa.Column("proposed_text", sa.Text, nullable=False),
        sa.Column("status", sa.String, nullable=False, server_default="pending"),
        sa.Column("created_by", sa.Integer,
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("contract_changes")
    op.drop_table("contract_versions")
