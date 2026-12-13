"""Screening decisions: one row per item of an attempt (M1 issue 1.10, RFC section 7.1).

No item text is stored: an item is known by its source and identifier, and what was
screened by a hash. Times are ISO-8601 text in UTC; ``ultra_instinct.storage.schema`` has
the reason. This file is frozen: it must keep building the schema as it was at this
revision, so it imports nothing from the application.

Revision ID: 0003_screening_decisions
Revises: 0002_model_calls
Create Date: 2026-12-13
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0003_screening_decisions"
down_revision: str | None = "0002_model_calls"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.create_table(
        "screening_decisions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=30), nullable=False),
        sa.Column("item_id", sa.String(length=64), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("screener", sa.String(length=50), nullable=False),
        sa.Column("screener_version", sa.String(length=50), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("threshold", sa.Float(), nullable=True),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "decision IN ('pass', 'quarantine')", name=op.f("ck_screening_decisions_decision")
        ),
        sa.CheckConstraint(
            "(decision = 'quarantine') = (reason_code IS NOT NULL)",
            name=op.f("ck_screening_decisions_reason_when_quarantined"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_screening_decisions_run_id_runs")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_screening_decisions")),
        sa.UniqueConstraint(
            "run_id", "attempt", "source", "item_id", name="uq_screening_decisions_once"
        ),
    )


def downgrade() -> None:
    op.drop_table("screening_decisions")
