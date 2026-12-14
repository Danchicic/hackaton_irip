import structlog

from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.sandbox import SandboxProvider, SandboxRef
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.config import Settings
from skillproof.domain.submissions.entities import SandboxStatus

logger = structlog.get_logger()


class SandboxReaper:
    """Removes expired sandboxes unless a review or an agent request still uses them (section 7.2)."""

    def __init__(self, uow: UnitOfWork, provider: SandboxProvider, clock: Clock, settings: Settings) -> None:
        self._uow = uow
        self._provider = provider
        self._clock = clock
        self._settings = settings

    async def reap(self) -> int:
        removed = 0
        for sandbox in await self._uow.sandboxes.list_expired(self._clock.now()):
            if await self._uow.review_runs.has_active(sandbox.attempt_id):
                continue
            if await self._uow.agent_requests.has_active_for_attempt(sandbox.attempt_id):
                continue
            if sandbox.external_ref:
                try:
                    await self._provider.destroy(
                        SandboxRef(
                            provider=sandbox.provider,
                            external_ref=sandbox.external_ref,
                            workdir=sandbox.workdir or self._settings.sandbox_workdir,
                        )
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("sandbox_destroy_failed", sandbox_id=str(sandbox.id), error_type=type(exc).__name__)
                    continue
            sandbox.status = SandboxStatus.STOPPED
            removed += 1
            logger.info("sandbox_destroyed", sandbox_id=str(sandbox.id), reason="expired")
        await self._uow.commit()
        return removed
