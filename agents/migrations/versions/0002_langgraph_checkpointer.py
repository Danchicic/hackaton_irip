"""LangGraph checkpointer tables.

`PostgresSaver.setup()` runs its own versioned migrations and uses CREATE INDEX CONCURRENTLY,
so it needs a separate autocommit connection outside the Alembic transaction.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

import psycopg
from alembic import context, op
from langgraph.checkpoint.postgres import PostgresSaver

from skillproof_agents.config import get_settings
from skillproof_agents.infrastructure.db.session import plain_postgres_url

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    url = context.config.get_main_option("sqlalchemy.url") or get_settings().database_url
    with psycopg.connect(plain_postgres_url(url), autocommit=True) as connection:
        PostgresSaver(connection).setup()  # type: ignore[arg-type]


def downgrade() -> None:
    for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints", "checkpoint_migrations"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
