"""Initial schema — all tables + FTS5 virtual table

Revision ID: 001
Revises:
Create Date: 2026-04-13
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── users ─────────────────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("email", sa.String, nullable=False, unique=True, index=True),
        sa.Column("full_name", sa.String, nullable=True),
        sa.Column("hashed_password", sa.String, nullable=False),
        sa.Column("role", sa.String, nullable=False, server_default="viewer"),
        sa.Column("department", sa.String, nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="1"),
        sa.Column("oauth_provider", sa.String, nullable=True),
        sa.Column("oauth_subject", sa.String, nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=True),
    )

    # ── contract_templates ────────────────────────────────────────────────────
    op.create_table(
        "contract_templates",
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("contract_type", sa.String, nullable=True, index=True),
        sa.Column("jurisdiction", sa.String, nullable=True, index=True),
        sa.Column("governing_law", sa.String, nullable=True),
        sa.Column("content", sa.Text, nullable=True),
        sa.Column("file_path", sa.String, nullable=True),
        sa.Column("tags", sa.String, nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="1"),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=True),
    )

    # ── contracts ─────────────────────────────────────────────────────────────
    op.create_table(
        "contracts",
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("title", sa.String, nullable=True, index=True),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("original_filename", sa.String, nullable=False),
        sa.Column("file_path", sa.String, nullable=False),
        sa.Column("file_type", sa.String, nullable=False),
        sa.Column("file_size_bytes", sa.Integer, nullable=True),
        sa.Column("contract_type", sa.String, nullable=True, index=True),
        sa.Column("department", sa.String, nullable=True),
        sa.Column("jurisdiction", sa.String, nullable=True, index=True),
        sa.Column("governing_law", sa.String, nullable=True),
        sa.Column("data_region", sa.String, nullable=True),
        sa.Column("counterparty_region", sa.String, nullable=True),
        sa.Column("counterparty_name", sa.String, nullable=True, index=True),
        sa.Column("counterparty_email", sa.String, nullable=True),
        sa.Column("lifecycle_status", sa.String, nullable=False, server_default="draft", index=True),
        sa.Column("effective_date", sa.Date, nullable=True),
        sa.Column("expiry_date", sa.Date, nullable=True, index=True),
        sa.Column("esign_provider", sa.String, nullable=True),
        sa.Column("esign_envelope_id", sa.String, nullable=True),
        sa.Column("esign_status", sa.String, nullable=True),
        sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("template_id", sa.Integer, sa.ForeignKey("contract_templates.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=True),
    )

    # ── audit_logs ────────────────────────────────────────────────────────────
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("entity_type", sa.String, nullable=False, index=True),
        sa.Column("entity_id", sa.Integer, nullable=True, index=True),
        sa.Column("action", sa.String, nullable=False, index=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("previous_value", sa.Text, nullable=True),
        sa.Column("new_value", sa.Text, nullable=True),
        sa.Column("ip_address", sa.String, nullable=True),
        sa.Column("user_agent", sa.String, nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False, index=True),
    )

    # ── review_assignments ────────────────────────────────────────────────────
    op.create_table(
        "review_assignments",
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("contract_id", sa.Integer, sa.ForeignKey("contracts.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("reviewer_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("review_order", sa.Integer, nullable=False, server_default="1"),
        sa.Column("status", sa.String, nullable=False, server_default="pending"),
        sa.Column("comments", sa.Text, nullable=True),
        sa.Column("reviewed_at", sa.DateTime, nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
    )

    # ── approval_chains ───────────────────────────────────────────────────────
    op.create_table(
        "approval_chains",
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("contract_id", sa.Integer, sa.ForeignKey("contracts.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("approver_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("approval_order", sa.Integer, nullable=False),
        sa.Column("status", sa.String, nullable=False, server_default="pending"),
        sa.Column("comments", sa.Text, nullable=True),
        sa.Column("decided_at", sa.DateTime, nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
    )

    # ── contract_comments ─────────────────────────────────────────────────────
    op.create_table(
        "contract_comments",
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("contract_id", sa.Integer, sa.ForeignKey("contracts.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("comment_type", sa.String, nullable=False, server_default="general"),
        sa.Column("is_resolved", sa.Boolean, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
    )

    # ── external_access_tokens ────────────────────────────────────────────────
    op.create_table(
        "external_access_tokens",
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("contract_id", sa.Integer, sa.ForeignKey("contracts.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("token", sa.String, nullable=False, unique=True, index=True),
        sa.Column("email", sa.String, nullable=False),
        sa.Column("access_type", sa.String, nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.Column("used_at", sa.DateTime, nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="1"),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
    )

    # ── FTS5 virtual table ────────────────────────────────────────────────────
    # Content table mirrors `contracts`; triggers keep it in sync.
    # Use raw DBAPI connection — op.execute() silently drops multi-statement
    # SQLite trigger DDL when Alembic wraps it in a transaction.
    conn = op.get_bind().connection

    conn.execute("""
        CREATE VIRTUAL TABLE contracts_fts USING fts5(
            title,
            description,
            counterparty_name,
            contract_type,
            governing_law,
            content='contracts',
            content_rowid='id'
        )
    """)

    # Populate FTS from existing rows (none at init, safe to run)
    conn.execute("INSERT INTO contracts_fts(contracts_fts) VALUES('rebuild')")

    # Triggers to keep FTS5 in sync
    conn.execute("""
        CREATE TRIGGER contracts_ai AFTER INSERT ON contracts BEGIN
            INSERT INTO contracts_fts(rowid, title, description, counterparty_name, contract_type, governing_law)
            VALUES (new.id, new.title, new.description, new.counterparty_name, new.contract_type, new.governing_law);
        END
    """)
    conn.execute("""
        CREATE TRIGGER contracts_ad AFTER DELETE ON contracts BEGIN
            INSERT INTO contracts_fts(contracts_fts, rowid, title, description, counterparty_name, contract_type, governing_law)
            VALUES ('delete', old.id, old.title, old.description, old.counterparty_name, old.contract_type, old.governing_law);
        END
    """)
    conn.execute("""
        CREATE TRIGGER contracts_au AFTER UPDATE ON contracts BEGIN
            INSERT INTO contracts_fts(contracts_fts, rowid, title, description, counterparty_name, contract_type, governing_law)
            VALUES ('delete', old.id, old.title, old.description, old.counterparty_name, old.contract_type, old.governing_law);
            INSERT INTO contracts_fts(rowid, title, description, counterparty_name, contract_type, governing_law)
            VALUES (new.id, new.title, new.description, new.counterparty_name, new.contract_type, new.governing_law);
        END
    """)


def downgrade() -> None:
    conn = op.get_bind().connection
    conn.execute("DROP TRIGGER IF EXISTS contracts_au")
    conn.execute("DROP TRIGGER IF EXISTS contracts_ad")
    conn.execute("DROP TRIGGER IF EXISTS contracts_ai")
    conn.execute("DROP TABLE IF EXISTS contracts_fts")

    op.drop_table("external_access_tokens")
    op.drop_table("contract_comments")
    op.drop_table("approval_chains")
    op.drop_table("review_assignments")
    op.drop_table("audit_logs")
    op.drop_table("contracts")
    op.drop_table("contract_templates")
    op.drop_table("users")
