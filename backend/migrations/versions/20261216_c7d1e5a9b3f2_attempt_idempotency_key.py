"""idempotency key of the submit request that created an attempt

A retry of `POST /api/student/assignments/{id}/submissions` with the same `Idempotency-Key` (double click,
lost response) returns the attempt it created instead of a hidden duplicate.

Revision ID: c7d1e5a9b3f2
Revises: c7e3a9d4b2f1
Create Date: 2026-12-16 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7d1e5a9b3f2"
down_revision: str | None = "c7e3a9d4b2f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("submission_attempts", sa.Column("idempotency_key", sa.String(100), nullable=True))
    op.create_unique_constraint(
        "uq_submission_attempts_idempotency_key", "submission_attempts", ["submission_id", "idempotency_key"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_submission_attempts_idempotency_key", "submission_attempts", type_="unique")
    op.drop_column("submission_attempts", "idempotency_key")
