"""First schema: runs and the result of each stage (M1 issue 1.5, ADR-001).

Times are ISO-8601 text in UTC; ``ultra_instinct.storage.schema`` has the reason. This
file is frozen: it must keep building the schema as it was at this revision, so it imports
nothing from the application.

Revision ID: 0001_runs_and_stage_results
Revises:
Create Date: 2026-12-13
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0001_runs_and_stage_results"
down_revision: str | None = None
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.create_table(
        "runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("cadence", sa.String(length=20), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.String(length=32), nullable=False),
        sa.Column("ended_at", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("briefing_status", sa.String(length=20), nullable=True),
        sa.Column("error_class", sa.String(length=100), nullable=True),
        sa.Column("application_version", sa.String(length=50), nullable=False),
        sa.Column("configuration_hash", sa.String(length=64), nullable=False),
        sa.CheckConstraint("cadence IN ('daily')", name=op.f("ck_runs_cadence")),
        sa.CheckConstraint(
            "status IN ('running', 'completed', 'failed')", name=op.f("ck_runs_status")
        ),
        sa.CheckConstraint(
            "briefing_status IS NULL OR briefing_status IN ('ready', 'degraded', 'empty')",
            name=op.f("ck_runs_briefing_status"),
        ),
        sa.CheckConstraint("attempt >= 1", name=op.f("ck_runs_attempt_positive")),
        sa.CheckConstraint(
            "(status = 'running') = (ended_at IS NULL)",
            name=op.f("ck_runs_ended_when_not_running"),
        ),
        sa.CheckConstraint(
            "(status = 'completed') = (briefing_status IS NOT NULL)",
            name=op.f("ck_runs_briefing_when_completed"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runs")),
        sa.UniqueConstraint("cadence", "local_date", name="uq_runs_key"),
    )
    op.create_table(
        "stage_results",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("stage", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("started_at", sa.String(length=32), nullable=False),
        sa.Column("ended_at", sa.String(length=32), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("input_hash", sa.String(length=64), nullable=True),
        sa.Column("counts", sa.Text(), nullable=False),
        sa.Column("reason", sa.String(length=64), nullable=True),
        sa.Column("error_class", sa.String(length=100), nullable=True),
        sa.CheckConstraint(
            "stage IN ('collect', 'preprocess', 'screen', 'synthesise', 'validate', 'export')",
            name=op.f("ck_stage_results_stage"),
        ),
        sa.CheckConstraint(
            "status IN ('succeeded', 'failed', 'skipped')", name=op.f("ck_stage_results_status")
        ),
        sa.CheckConstraint("duration_ms >= 0", name=op.f("ck_stage_results_duration_not_negative")),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f("fk_stage_results_run_id_runs")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stage_results")),
        sa.UniqueConstraint("run_id", "attempt", "stage", name="uq_stage_results_once"),
    )


def downgrade() -> None:
    op.drop_table("stage_results")
    op.drop_table("runs")
