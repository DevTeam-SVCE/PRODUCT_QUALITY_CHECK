"""Replace queue state with synchronous inspection status.

Revision ID: 0003_synchronous_inspections
Revises: 0002_inspection_job_leases
"""
from alembic import op
import sqlalchemy as sa


revision = "0003_synchronous_inspections"
down_revision = "0002_inspection_job_leases"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    running_count = bind.execute(
        sa.text("SELECT count(*) FROM inspections WHERE job_status = 'RUNNING'")
    ).scalar_one()
    if running_count:
        raise RuntimeError(
            f"Cannot remove queue ownership while {running_count} inspection(s) are RUNNING. "
            "Stop submissions and workers, resolve each active inspection, and retry the migration."
        )

    op.execute(sa.text(
        "UPDATE inspections SET job_status = 'FAILED', "
        "error_code = 'QUEUE_REMOVED', "
        "error_message = 'Inspection was not processed before the synchronous architecture migration.', "
        "completed_at = COALESCE(completed_at, now()) "
        "WHERE job_status = 'QUEUED'"
    ))
    op.drop_index("ix_inspections_queued_available_created", table_name="inspections")
    op.drop_index("ix_inspections_running_lease_expiry", table_name="inspections")
    op.drop_constraint("ck_inspections_lease_state", "inspections", type_="check")
    op.drop_constraint("ck_inspections_attempt_count_nonnegative", "inspections", type_="check")
    op.drop_constraint("ck_inspections_job_status", "inspections", type_="check")
    op.alter_column(
        "inspections",
        "job_status",
        new_column_name="status",
        existing_type=sa.String(length=16),
        existing_nullable=False,
        existing_server_default="QUEUED",
        server_default="PROCESSING",
    )
    op.create_check_constraint(
        "ck_inspections_status",
        "inspections",
        "status IN ('PROCESSING', 'COMPLETED', 'FAILED')",
    )
    for column in ("heartbeat_at", "lease_expires_at", "lease_token", "worker_id", "available_at", "attempt_count"):
        op.drop_column("inspections", column)


def downgrade():
    bind = op.get_bind()
    processing_count = bind.execute(
        sa.text("SELECT count(*) FROM inspections WHERE status = 'PROCESSING'")
    ).scalar_one()
    if processing_count:
        raise RuntimeError(
            f"Cannot restore queue schema while {processing_count} inspection(s) are PROCESSING. "
            "Wait for requests to finish or explicitly resolve those records before retrying."
        )

    op.drop_constraint("ck_inspections_status", "inspections", type_="check")
    op.alter_column(
        "inspections",
        "status",
        new_column_name="job_status",
        existing_type=sa.String(length=16),
        existing_nullable=False,
        existing_server_default="PROCESSING",
        server_default="QUEUED",
    )
    op.create_check_constraint(
        "ck_inspections_job_status",
        "inspections",
        "job_status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED')",
    )
    op.add_column(
        "inspections",
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column("inspections", sa.Column("available_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("inspections", sa.Column("worker_id", sa.String(length=128), nullable=True))
    op.add_column("inspections", sa.Column("lease_token", sa.Uuid(), nullable=True))
    op.add_column("inspections", sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("inspections", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(sa.text("UPDATE inspections SET available_at = created_at WHERE available_at IS NULL"))
    op.alter_column(
        "inspections",
        "available_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )
    op.create_check_constraint(
        "ck_inspections_attempt_count_nonnegative",
        "inspections",
        "attempt_count >= 0",
    )
    op.create_check_constraint(
        "ck_inspections_lease_state",
        "inspections",
        "(job_status = 'RUNNING' AND worker_id IS NOT NULL AND lease_token IS NOT NULL "
        "AND lease_expires_at IS NOT NULL AND heartbeat_at IS NOT NULL) OR "
        "(job_status <> 'RUNNING' AND worker_id IS NULL AND lease_token IS NULL "
        "AND lease_expires_at IS NULL AND heartbeat_at IS NULL)",
    )
    op.create_index(
        "ix_inspections_queued_available_created",
        "inspections",
        ["available_at", "created_at"],
        postgresql_where=sa.text("job_status = 'QUEUED'"),
    )
    op.create_index(
        "ix_inspections_running_lease_expiry",
        "inspections",
        ["lease_expires_at"],
        postgresql_where=sa.text("job_status = 'RUNNING'"),
    )
