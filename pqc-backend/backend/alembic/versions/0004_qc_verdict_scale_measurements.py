"""QC verdict, scale source, client request id and measured feature values.

Adds nullable columns only; existing inspections keep result_status NULL ("not evaluated") and their feature
rows keep the new columns NULL: nothing is back-filled or recomputed.

Revision ID: 0004_qc_verdict_scale
Revises: 0003_synchronous_inspections
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0004_qc_verdict_scale"
down_revision = "0003_synchronous_inspections"
branch_labels = None
depends_on = None

VERDICTS = "('PASS', 'REJECT', 'NEEDS_REVIEW', 'DETECTION_ONLY')"
SCALE_SOURCES = "('capture_calibration', 'manual_entry', 'drawing_fit', 'none')"


def upgrade():
    bind = op.get_bind()
    unexpected = bind.execute(sa.text(
        f"SELECT count(*) FROM inspections WHERE result_status IS NOT NULL AND result_status NOT IN {VERDICTS}"
    )).scalar_one()
    if unexpected:
        raise RuntimeError(
            f"{unexpected} inspection(s) carry a result_status outside {VERDICTS}; resolve them before migrating."
        )
    op.add_column("inspections", sa.Column("scale_source", sa.String(length=32), nullable=True))
    op.add_column("inspections", sa.Column("verdict_rule_version", sa.String(length=64), nullable=True))
    op.add_column("inspections", sa.Column("verdict_details", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("inspections", sa.Column("client_request_id", sa.Uuid(), nullable=True))
    op.create_index("ux_inspections_client_request_id", "inspections", ["client_request_id"], unique=True)
    op.create_check_constraint(
        "ck_inspections_result_status", "inspections", f"result_status IS NULL OR result_status IN {VERDICTS}"
    )
    op.create_check_constraint(
        "ck_inspections_scale_source", "inspections", f"scale_source IS NULL OR scale_source IN {SCALE_SOURCES}"
    )
    for name, column_type in (
        ("dimension_check", sa.String(length=64)),
        ("position_dev_mm", sa.Float()),
        ("diameter_dev_mm", sa.Float()),
        ("tol_mm", sa.Float()),
        ("pos_tol_mm", sa.Float()),
        ("tol_source", sa.String(length=32)),
        ("qc_status", sa.String(length=32)),
    ):
        op.add_column("inspection_feature_results", sa.Column(name, column_type, nullable=True))


def downgrade():
    for name in ("qc_status", "tol_source", "pos_tol_mm", "tol_mm", "diameter_dev_mm", "position_dev_mm",
                 "dimension_check"):
        op.drop_column("inspection_feature_results", name)
    op.drop_constraint("ck_inspections_scale_source", "inspections", type_="check")
    op.drop_constraint("ck_inspections_result_status", "inspections", type_="check")
    op.drop_index("ux_inspections_client_request_id", table_name="inspections")
    for name in ("client_request_id", "verdict_details", "verdict_rule_version", "scale_source"):
        op.drop_column("inspections", name)
