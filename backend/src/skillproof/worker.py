"""Worker entry point: ``taskiq worker skillproof.worker:broker``; scheduler: ``skillproof.worker:scheduler``."""

from dishka.integrations.taskiq import TaskiqProvider, setup_dishka
from taskiq import TaskiqEvents, TaskiqScheduler, TaskiqState
from taskiq.schedule_sources import LabelScheduleSource

from skillproof.application.interfaces import tasks as names
from skillproof.config import get_settings
from skillproof.infrastructure.db.mapping import map_entities
from skillproof.infrastructure.logging import configure_logging
from skillproof.infrastructure.tasks.broker import broker
from skillproof.ioc import build_container
from skillproof.presentation.worker.middleware import LoggingMiddleware
from skillproof.presentation.worker.tasks import handlers

settings = get_settings()
configure_logging(settings.log_format, settings.log_level)
map_entities()
container = build_container(TaskiqProvider(), settings=settings, broker=broker)
broker.add_middlewares(LoggingMiddleware())
setup_dishka(container, broker)

broker.register_task(handlers.run_pipeline, task_name=names.RUN_PIPELINE, timeout=1800)
broker.register_task(handlers.start_review, task_name=names.START_REVIEW)
broker.register_task(handlers.compute_similarity, task_name=names.COMPUTE_SIMILARITY)
broker.register_task(handlers.process_agent_request, task_name=names.PROCESS_AGENT_REQUEST)
broker.register_task(handlers.sync_memory_rules, task_name=names.SYNC_MEMORY_RULES)
broker.register_task(handlers.inspect_file, task_name=names.INSPECT_FILE)
broker.register_task(handlers.detect_ai_generation, task_name=names.DETECT_AI_GENERATION, timeout=1800)
broker.register_task(
    handlers.sweep_ai_detections, task_name=names.SWEEP_AI_DETECTIONS, schedule=[{"cron": "* * * * *"}]
)
broker.register_task(
    handlers.poll_agent_runs,
    task_name=names.POLL_AGENT_RUNS,
    schedule=[{"interval": max(1, int(settings.agent_poll_interval_s))}],
)
broker.register_task(handlers.reap_sandboxes, task_name=names.REAP_SANDBOXES, schedule=[{"cron": "*/5 * * * *"}])
broker.register_task(handlers.reap_orphan_files, task_name=names.REAP_ORPHAN_FILES, schedule=[{"cron": "17 * * * *"}])

scheduler = TaskiqScheduler(broker, sources=[LabelScheduleSource(broker)])


@broker.on_event(TaskiqEvents.WORKER_SHUTDOWN)
async def _close_container(state: TaskiqState) -> None:
    await container.close()
