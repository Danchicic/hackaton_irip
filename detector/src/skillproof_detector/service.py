"""Model lifecycle and bounded execution: one model per process, one inference at a time."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Literal, TypeVar

from skillproof_detector.code_detector import CodeDetector
from skillproof_detector.errors import InferenceFailedError, ModelCheckError, ModelUnavailableError
from skillproof_detector.logs import log
from skillproof_detector.pinned import PINNED
from skillproof_detector.settings import Settings
from skillproof_detector.text_detector import TextDetector

Detector = CodeDetector | TextDetector
Status = Literal["loading", "ready", "error", "disabled"]
Loader = Callable[[Settings], Detector]
SelfTest = Callable[[Detector], float]
T = TypeVar("T")


def _safe_reason(exc: BaseException) -> str:
    """Our own check messages are safe; for library errors only the type is exposed (messages may hold paths/URLs)."""
    if isinstance(exc, ModelCheckError):
        return str(exc)
    return f"model load failed: {type(exc).__name__}"


class DetectorService:
    def __init__(self, settings: Settings, loader: Loader, self_test: SelfTest) -> None:
        self.settings = settings
        self.pinned = PINNED[settings.model]
        self._loader = loader
        self._self_test = self_test
        self._detector: Detector | None = None
        self.status: Status = "loading"
        self.reason: str | None = "starting"
        self._stop = threading.Event()
        self._lock = asyncio.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="inference")
        self._loader_thread: threading.Thread | None = None

    # lifecycle -----------------------------------------------------------------------------------------------

    def start(self) -> None:
        if not self.settings.enabled:
            self.status, self.reason = "disabled", "disabled by DETECTOR_ENABLED=false"
            log("model.disabled", model=self.pinned.kind)
            return
        if not self.settings.service_token.get_secret_value():
            self.status, self.reason = "error", "DETECTOR_SERVICE_TOKEN is not set"
            log("model.misconfigured", model=self.pinned.kind, reason=self.reason)
            return
        self._loader_thread = threading.Thread(target=self._load_forever, name="model-loader", daemon=True)
        self._loader_thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _load_forever(self) -> None:
        attempt = 0
        while not self._stop.is_set():
            attempt += 1
            self.status, self.reason = "loading", "loading weights"
            started = time.monotonic()
            log("model.loading", model=self.pinned.kind, attempt=attempt)
            try:
                detector = self._loader(self.settings)
                probability = self._self_test(detector)
            except Exception as exc:  # noqa: BLE001 - any failure keeps the service in "error" and retries
                self.status, self.reason = "error", _safe_reason(exc)
                log(
                    "model.load_failed",
                    model=self.pinned.kind,
                    attempt=attempt,
                    reason=self.reason,
                    retry_in_s=self.settings.load_retry_s,
                    duration_s=round(time.monotonic() - started, 2),
                )
                self._stop.wait(self.settings.load_retry_s)
                continue
            self._detector = detector
            self.status, self.reason = "ready", None
            log(
                "model.ready",
                model=self.pinned.kind,
                model_id=self.pinned.model_id,
                revision=self.pinned.revision,
                self_test_probability=round(probability, 6),
                duration_s=round(time.monotonic() - started, 2),
            )
            return

    # inference -----------------------------------------------------------------------------------------------

    async def run(self, fn: Callable[[Detector, threading.Event], T]) -> T:
        """Run ``fn`` in the single inference thread with the request deadline ``DETECTOR_TIMEOUT_S``.

        Waiting for the previous request counts against the deadline. On timeout the worker is told to stop
        (between batches for torch, ``RunOptions.terminate`` for ONNX); the lock is released only when the
        worker has actually finished, so inferences never overlap.
        """
        detector = self._detector
        if self.status != "ready" or detector is None:
            raise ModelUnavailableError(f"model is {self.status}")
        deadline = time.monotonic() + self.settings.timeout_s
        try:
            await asyncio.wait_for(self._lock.acquire(), timeout=self.settings.timeout_s)
        except TimeoutError as exc:
            raise ModelUnavailableError("model is busy, try again later") from exc

        cancel = threading.Event()
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(self._executor, fn, detector, cancel)

        def abandon() -> None:
            cancel.set()
            detector.interrupt()
            future.add_done_callback(self._release_after_worker)

        try:
            result = await asyncio.wait_for(asyncio.shield(future), timeout=max(deadline - time.monotonic(), 0.001))
        except TimeoutError as exc:
            abandon()
            raise InferenceFailedError(f"inference timed out after {self.settings.timeout_s:g}s") from exc
        except asyncio.CancelledError:
            abandon()
            raise
        except BaseException:
            self._lock.release()
            raise
        self._lock.release()
        return result

    def _release_after_worker(self, future: asyncio.Future[object]) -> None:
        if not future.cancelled():
            future.exception()  # mark as retrieved; the request already got its timeout error
        self._lock.release()
