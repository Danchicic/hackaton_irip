"""PostgreSQL run queue: one statement reserves a run with FOR UPDATE SKIP LOCKED."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from skillproof_agents.application.interfaces.queue import ClaimedRun, RunQueue
from skillproof_agents.domain.runs import QUEUED_OPERATIONS
from skillproof_agents.infrastructure.db.models import AgentRunRow
from skillproof_agents.infrastructure.db.repositories import run_from_row

_CLAIM = text(
    """
    WITH candidate AS (
        SELECT id, status AS previous_status
        FROM agent_runs
        WHERE operation = ANY(:operations)
          AND (status = 'queued' OR (status = 'running' AND lease_expires_at < now()))
        ORDER BY created_at
        FOR UPDATE SKIP LOCKED
        LIMIT 1
    )
    UPDATE agent_runs AS r
    SET status = 'running',
        lease_owner = :worker_id,
        lease_expires_at = now() + make_interval(secs => :lease_s),
        started_at = COALESCE(r.started_at, now()),
        recovery_count = r.recovery_count + CASE WHEN c.previous_status = 'running' THEN 1 ELSE 0 END
    FROM candidate AS c
    WHERE r.id = c.id
    RETURNING r.id, c.previous_status
    """
)

_EXTEND = text(
    """
    UPDATE agent_runs
    SET lease_expires_at = now() + make_interval(secs => :lease_s)
    WHERE id = :run_id AND lease_owner = :worker_id AND status = 'running'
    """
)


class PostgresRunQueue(RunQueue):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def claim(self, *, worker_id: str, lease_s: int) -> ClaimedRun | None:
        async with self._factory() as session:
            row = (
                await session.execute(
                    _CLAIM,
                    {
                        "operations": [op.value for op in QUEUED_OPERATIONS],
                        "worker_id": worker_id,
                        "lease_s": lease_s,
                    },
                )
            ).first()
            await session.commit()
            if row is None:
                return None
            run_row = await session.get(AgentRunRow, row.id, populate_existing=True)
            assert run_row is not None
            return ClaimedRun(run=run_from_row(run_row), recovered=row.previous_status == "running")

    async def extend(self, run_id: UUID, *, worker_id: str, lease_s: int) -> bool:
        async with self._factory() as session:
            result = await session.execute(_EXTEND, {"run_id": run_id, "worker_id": worker_id, "lease_s": lease_s})
            await session.commit()
            return bool(getattr(result, "rowcount", 0))
