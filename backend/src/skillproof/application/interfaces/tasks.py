from abc import ABC, abstractmethod
from typing import Any

RUN_PIPELINE = "run_pipeline"
START_REVIEW = "start_review"
COMPUTE_SIMILARITY = "compute_similarity"
PROCESS_AGENT_REQUEST = "process_agent_request"
POLL_AGENT_RUNS = "poll_agent_runs"
SYNC_MEMORY_RULES = "sync_memory_rules"
INSPECT_FILE = "inspect_file"
REAP_SANDBOXES = "reap_sandboxes"
REAP_ORPHAN_FILES = "reap_orphan_files"
DETECT_AI_GENERATION = "detect_ai_generation"
SWEEP_AI_DETECTIONS = "sweep_ai_detections"


class TaskQueue(ABC):
    @abstractmethod
    async def enqueue(self, task_name: str, **kwargs: Any) -> None:
        """Put a task into the queue. Called only after the transaction is committed."""
