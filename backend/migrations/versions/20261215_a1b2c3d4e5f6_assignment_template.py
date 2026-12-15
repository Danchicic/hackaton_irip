"""assignment starter code (template) for the similarity check

Revision ID: a1b2c3d4e5f6
Revises: 815dc83dbfb8
Create Date: 2026-12-15 14:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "815dc83dbfb8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("assignment_versions", sa.Column("template_file_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_assignment_versions_template_file_id_files",
        "assignment_versions",
        "files",
        ["template_file_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_assignment_versions_template_file_id", "assignment_versions", ["template_file_id"])


def downgrade() -> None:
    op.drop_index("ix_assignment_versions_template_file_id", table_name="assignment_versions")
    op.drop_constraint("fk_assignment_versions_template_file_id_files", "assignment_versions", type_="foreignkey")
    op.drop_column("assignment_versions", "template_file_id")
