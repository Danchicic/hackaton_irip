from abc import ABC, abstractmethod

from skillproof.application.dto.detection import (
    CodeDetectionResult,
    CodeFileInput,
    DetectorHealth,
    TextDetectionResult,
)
from skillproof.domain.detection.entities import AiDetectionKind


class DetectorError(Exception):
    """A detector call failed. ``code`` is the detector's machine code or a transport code.

    ``retryable`` — the same input may succeed later (model loading, network, inference crash).
    ``detail`` is never shown to the teacher: the service maps ``code`` to a safe reason.
    """

    def __init__(self, code: str, *, retryable: bool, detail: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.detail = detail


class DetectorClient(ABC):
    """Internal AI-generation detectors: code (CodeGenDetect-CodeBert) and text (ModernBERT)."""

    @abstractmethod
    async def detect_code(self, files: list[CodeFileInput]) -> CodeDetectionResult: ...

    @abstractmethod
    async def detect_text(self, text: str) -> TextDetectionResult: ...

    @abstractmethod
    async def health(self, kind: AiDetectionKind) -> DetectorHealth: ...
