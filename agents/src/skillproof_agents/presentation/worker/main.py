"""Background worker: claims queued review runs from PostgreSQL and keeps their lease alive."""

import asyncio
import contextlib
import functools
import os
import signal
import socket
from uuid import uuid4

import structlog
from sqlalchemy.exc import SQLAlchemyError

from skillproof_agents.application.interfaces.queue import ClaimedRun, RunQueue
from skillproof_agents.application.memory.service import MemoryService
from skillproof_agents.application.reviews.processor import ReviewProcessor
from skillproof_agents.config import Settings, get_settings
from skillproof_agents.infrastructure.logging import configure_logging
from skillproof_agents.ioc import make_container

logger = structlog.get_logger(__name__)


class Worker:
    def __init__(
        self, *, queue: RunQueue, processor: ReviewProcessor, memory: MemoryService, settings: Settings
    ) -> None:
        self._queue = queue
        self._processor = processor
        self._memory = memory
        self._settings = settings
        self.worker_id = f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:6]}"
        self._stop = asyncio.Event()
        self._tasks: set[asyncio.Task[None]] = set()

    def stop(self) -> None:
        self._stop.set()

    async def process_next(self) -> bool:
        """Claim and fully process one run. Returns False when the queue is empty."""
        claimed = await self._queue.claim(worker_id=self.worker_id, lease_s=self._settings.worker_lease_s)
        if claimed is None:
            return False
        await self._process_with_lease(claimed)
        return True

    async def _process_with_lease(self, claimed: ClaimedRun) -> None:
        run_id = claimed.run.id
        processing = asyncio.create_task(self._processor.process(claimed))

        async def heartbeat() -> None:
            interval = max(1.0, self._settings.worker_lease_s / 3)
            while not processing.done():
                await asyncio.sleep(interval)
                if processing.done():
                    return
                try:
                    alive = await self._queue.extend(
                        run_id, worker_id=self.worker_id, lease_s=self._settings.worker_lease_s
                    )
                except SQLAlchemyError:
                    logger.warning("lease_extend_failed", run_id=str(run_id))
                    continue
                if not alive:
                    # Another worker took the run over: stop without writing a result.
                    logger.warning("lease_lost", run_id=str(run_id))
                    processing.cancel()
                    return

        beat = asyncio.create_task(heartbeat())
        try:
            await processing
        except asyncio.CancelledError:
            if not processing.cancelled():
                raise
        finally:
            beat.cancel()

    async def _resync_memory(self) -> None:
        while not self._stop.is_set():
            try:
                synced = await self._memory.resync()
                if synced:
                    logger.info("memory_resynced", count=synced)
            except Exception:
                logger.exception("memory_resync_failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=self._settings.memory_resync_interval_s)

    def _task_done(self, task: asyncio.Task[None], *, slots: asyncio.Semaphore) -> None:
        self._tasks.discard(task)
        slots.release()

    async def run(self) -> None:
        logger.info("worker_started", worker_id=self.worker_id, concurrency=self._settings.worker_concurrency)
        slots = asyncio.Semaphore(self._settings.worker_concurrency)
        resync = asyncio.create_task(self._resync_memory())
        while not self._stop.is_set():
            await slots.acquire()
            try:
                claimed = await self._queue.claim(worker_id=self.worker_id, lease_s=self._settings.worker_lease_s)
            except SQLAlchemyError:
                logger.exception("queue_claim_failed")
                claimed = None
            if claimed is None:
                slots.release()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=self._settings.worker_poll_interval_s)
                continue
            task = asyncio.create_task(self._process_with_lease(claimed))
            self._tasks.add(task)
            task.add_done_callback(functools.partial(self._task_done, slots=slots))
        resync.cancel()
        if self._tasks:
            # Unfinished runs keep `running` and are recovered by another worker after the lease.
            for task in self._tasks:
                task.cancel()
            await asyncio.gather(*self._tasks, return_exceptions=True)
        logger.info("worker_stopped", worker_id=self.worker_id)


async def amain(settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    configure_logging(log_format=settings.log_format, level=settings.log_level)
    container = make_container(settings)
    try:
        worker = Worker(
            queue=await container.get(RunQueue),
            processor=await container.get(ReviewProcessor),
            memory=await container.get(MemoryService),
            settings=settings,
        )
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, worker.stop)
        await worker.run()
    finally:
        await container.close()


def main() -> None:
    asyncio.run(amain())


if __name__ == "__main__":
    main()
