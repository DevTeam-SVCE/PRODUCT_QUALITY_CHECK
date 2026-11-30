"""Initial backend schema.

Revision ID: 0001_backend_schema
Revises:
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0001_backend_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_table(
        "inspections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("job_status", sa.String(length=16), server_default="QUEUED", nullable=False),
        sa.Column("result_status", sa.String(length=32), nullable=True),
        sa.Column("profile", sa.String(length=32), nullable=True),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("summary", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "job_status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED')",
            name="ck_inspections_job_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_inspections_user_id", "inspections", ["user_id"], unique=False)
    op.create_index("ix_inspections_status_created_at", "inspections", ["job_status", "created_at"])
    op.create_index("ix_inspections_result_status_created_at", "inspections", ["result_status", "created_at"])

    op.create_table(
        "files",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("inspection_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("storage_key", sa.String(length=1024), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("media_type", sa.String(length=127), nullable=True),
        sa.Column("extension", sa.String(length=16), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('SOURCE_IMAGE', 'SOURCE_DRAWING', 'ANNOTATED_IMAGE', "
            "'REPORT_JSON', 'MEASUREMENTS_CSV', 'DEBUG_IMAGE')",
            name="ck_files_kind",
        ),
        sa.ForeignKeyConstraint(["inspection_id"], ["inspections.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key"),
    )
    op.create_index("ix_files_inspection_id", "files", ["inspection_id"], unique=False)
    op.create_index("ix_files_inspection_kind", "files", ["inspection_id", "kind"])

    op.create_table(
        "inspection_feature_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("inspection_id", sa.Uuid(), nullable=False),
        sa.Column("feature_id", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("nominal_size", sa.Float(), nullable=True),
        sa.Column("measured_size", sa.Float(), nullable=True),
        sa.Column("nominal_x", sa.Float(), nullable=True),
        sa.Column("nominal_y", sa.Float(), nullable=True),
        sa.Column("measured_x", sa.Float(), nullable=True),
        sa.Column("measured_y", sa.Float(), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["inspection_id"], ["inspections.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_feature_results_inspection_status", "inspection_feature_results", ["inspection_id", "status"]
    )
    op.create_index(
        "ix_feature_results_inspection_feature", "inspection_feature_results", ["inspection_id", "feature_id"]
    )


def downgrade():
    op.drop_index("ix_feature_results_inspection_feature", table_name="inspection_feature_results")
    op.drop_index("ix_feature_results_inspection_status", table_name="inspection_feature_results")
    op.drop_table("inspection_feature_results")
    op.drop_index("ix_files_inspection_kind", table_name="files")
    op.drop_index("ix_files_inspection_id", table_name="files")
    op.drop_table("files")
    op.drop_index("ix_inspections_result_status_created_at", table_name="inspections")
    op.drop_index("ix_inspections_status_created_at", table_name="inspections")
    op.drop_index("ix_inspections_user_id", table_name="inspections")
    op.drop_table("inspections")
    op.drop_table("users")
