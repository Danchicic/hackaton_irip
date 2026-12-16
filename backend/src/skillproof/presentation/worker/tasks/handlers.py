"""Taskiq tasks. Each task is a thin wrapper over one application scenario."""

import uuid

import structlog
from dishka.integrations.taskiq import FromDishka, inject

from skillproof.application.agents.processor import AgentRequestProcessor
from skillproof.application.detection.service import AiDetectionService
from skillproof.application.files.service import FileService
from skillproof.application.memory.profile import ProfileService
from skillproof.application.pipeline.reaper import SandboxReaper
from skillproof.application.pipeline.runner import PipelineService
from skillproof.application.reviews.review import ReviewService
from skillproof.application.reviews.similarity import SimilarityService

logger = structlog.get_logger()


@inject(patch_module=True)
async def run_pipeline(attempt_id: str, run_id: str, pipeline: FromDishka[PipelineService]) -> None:
    await pipeline.run(uuid.UUID(attempt_id), uuid.UUID(run_id))


@inject(patch_module=True)
async def start_review(attempt_id: str, reviews: FromDishka[ReviewService], review_run_id: str | None = None) -> None:
    await reviews.start(uuid.UUID(attempt_id), uuid.UUID(review_run_id) if review_run_id else None)


@inject(patch_module=True)
async def compute_similarity(attempt_id: str, similarity: FromDishka[SimilarityService]) -> None:
    await similarity.compute(uuid.UUID(attempt_id))


@inject(patch_module=True)
async def process_agent_request(request_id: str, processor: FromDishka[AgentRequestProcessor]) -> None:
    await processor.process(uuid.UUID(request_id))


@inject(patch_module=True)
async def poll_agent_runs(reviews: FromDishka[ReviewService]) -> None:
    await reviews.poll()


@inject(patch_module=True)
async def sync_memory_rules(version_id: str, profile: FromDishka[ProfileService]) -> None:
    """After publication: hand the publication context to the agents' background profile update."""
    await profile.publish(uuid.UUID(version_id))


@inject(patch_module=True)
async def inspect_file(file_id: str, files: FromDishka[FileService]) -> None:
    await files.inspect_file(uuid.UUID(file_id))


@inject(patch_module=True)
async def reap_sandboxes(reaper: FromDishka[SandboxReaper]) -> None:
    removed = await reaper.reap()
    if removed:
        logger.info("sandboxes_reaped", count=removed)


@inject(patch_module=True)
async def reap_orphan_files(files: FromDishka[FileService]) -> None:
    removed = await files.reap_orphans()
    if removed:
        logger.info("orphan_files_reaped", count=removed)


@inject(patch_module=True)
async def detect_ai_generation(attempt_id: str, detection: FromDishka[AiDetectionService]) -> None:
    """Separate from the review: deploy, tests, questions and feedback never wait for it."""
    await detection.run(uuid.UUID(attempt_id))


@inject(patch_module=True)
async def sweep_ai_detections(detection: FromDishka[AiDetectionService]) -> None:
    queued = await detection.sweep()
    if queued:
        logger.info("ai_detections_requeued", count=queued)
