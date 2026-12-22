"""User authentication: password hash and active flag on users, login sessions.

Additive only: two columns on users (password_hash NULL = cannot log in; is_active defaults to true) and a new
auth_sessions table. No existing row is changed; inspections are untouched. Downgrade drops exactly these.

Revision ID: 0005_user_authentication
Revises: 0004_qc_verdict_scale
"""
from alembic import op
import sqlalchemy as sa


revision = "0005_user_authentication"
down_revision = "0004_qc_verdict_scale"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("password_hash", sa.String(length=255), nullable=True))
    op.add_column("users", sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])


def downgrade():
    op.drop_index("ix_auth_sessions_user_id", table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_column("users", "is_active")
    op.drop_column("users", "password_hash")
