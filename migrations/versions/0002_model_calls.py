"""Model calls: one row per call, whatever came of it (M1 issue 1.11, ADR-005).

Times are ISO-8601 text in UTC and amounts are exact decimals as text;
``ultra_instinct.storage.schema`` has the reasons. This file is frozen: it must keep
building the schema as it was at this revision, so it imports nothing from the application.

Revision ID: 0002_model_calls
Revises: 0001_runs_and_stage_results
Create Date: 2026-12-13
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0002_model_calls"
down_revision: str | None = "0001_runs_and_stage_results"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.create_table(
        "model_calls",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.String(length=30), nullable=False),
        sa.Column("prompt_version", sa.String(length=50), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("effort", sa.String(length=10), nullable=False),
        sa.Column("max_output_tokens", sa.Integer(), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("tokens_in", sa.Integer(), nullable=False),
        sa.Column("tokens_out", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.String(length=40), nullable=False),
        sa.Column("worst_case_usd", sa.String(length=40), nullable=False),
        sa.Column("prices_verified_on", sa.Date(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_class", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.String(length=32), nullable=False),
        sa.CheckConstraint("purpose IN ('synthesis')", name=op.f("ck_model_calls_purpose")),
        sa.CheckConstraint(
            "status IN ('succeeded', 'refused', 'budget_refused', 'failed')",
            name=op.f("ck_model_calls_status"),
        ),
        sa.CheckConstraint(
            "tokens_in >= 0 AND tokens_out >= 0 AND max_output_tokens > 0",
            name=op.f("ck_model_calls_tokens_not_negative"),
        ),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f("fk_model_calls_run_id_runs")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_calls")),
    )


def downgrade() -> None:
    op.drop_table("model_calls")
