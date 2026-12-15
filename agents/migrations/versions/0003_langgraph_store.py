"""LangGraph Store tables for the teacher preference profile (docs/specs/skillproof-long-term-memory.md).

`PostgresStore.setup()` runs its own versioned migrations, so like the checkpointer it gets a separate
autocommit connection. No vector index: preferences are read by exact namespace, not by similarity.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import psycopg
from alembic import context, op
from langgraph.store.postgres import PostgresStore

from skillproof_agents.config import get_settings
from skillproof_agents.infrastructure.db.session import plain_postgres_url

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    url = context.config.get_main_option("sqlalchemy.url") or get_settings().database_url
    with psycopg.connect(plain_postgres_url(url), autocommit=True) as connection:
        PostgresStore(connection).setup()  # type: ignore[arg-type]


def downgrade() -> None:
    for table in ("store_vectors", "vector_migrations", "store", "store_migrations"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
