"""AI-generation probability of an attempt (docs/specs/irip-final/04-ai-detection.md)

Revision ID: c7e3a9d4b2f1
Revises: a1b2c3d4e5f6
Create Date: 2026-12-16 12:00:00

Old attempts get no row: the teacher sees «—» until a re-run is requested.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c7e3a9d4b2f1"
down_revision: str | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_detections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_version_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Enum("code", "text", name="aidetectionkind", native_enum=False, length=32), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "running",
                "done",
                "partial",
                "insufficient_data",
                "unsupported_language",
                "not_applicable",
                "disabled",
                "failed",
                name="aidetectionstatus",
                native_enum=False,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("probability", sa.Float(precision=53), nullable=True),
        sa.Column("percent", sa.SmallInteger(), nullable=True),
        sa.Column("model_id", sa.String(length=200), nullable=True),
        sa.Column("model_revision", sa.String(length=100), nullable=True),
        sa.Column("algorithm_version", sa.String(length=200), nullable=True),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("input_object_key", sa.String(length=500), nullable=True),
        sa.Column("source_sha256", sa.String(length=64), nullable=True),
        sa.Column("commit_sha", sa.String(length=64), nullable=True),
        sa.Column(
            "coverage",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("generation", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("percent BETWEEN 0 AND 100", name=op.f("ck_ai_detections_percent_range")),
        sa.CheckConstraint("probability >= 0 AND probability <= 1", name=op.f("ck_ai_detections_probability_range")),
        sa.ForeignKeyConstraint(
            ["assignment_version_id"],
            ["assignment_versions.id"],
            name=op.f("fk_ai_detections_assignment_version_id_assignment_versions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["attempt_id"],
            ["submission_attempts.id"],
            name=op.f("fk_ai_detections_attempt_id_submission_attempts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_detections")),
        sa.UniqueConstraint("attempt_id", name=op.f("uq_ai_detections_attempt_id")),
    )
    op.create_index(
        op.f("ix_ai_detections_assignment_version_id"), "ai_detections", ["assignment_version_id"], unique=False
    )
    op.create_index(op.f("ix_ai_detections_input_fingerprint"), "ai_detections", ["input_fingerprint"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_ai_detections_input_fingerprint"), table_name="ai_detections")
    op.drop_index(op.f("ix_ai_detections_assignment_version_id"), table_name="ai_detections")
    op.drop_table("ai_detections")
