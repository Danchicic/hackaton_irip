"""HttpDetectorClient: the internal detector services (``GET /health``, ``POST /v1/detect``).

Code goes to ``DETECTOR_CODE_URL``, text to ``DETECTOR_TEXT_URL``; both take ``Authorization: Bearer
<DETECTOR_SERVICE_TOKEN>``. Errors are ``{code, detail}``; the detail is logged by code only, never the input.
"""

from typing import Any

import httpx
import structlog

from skillproof.application.dto.detection import (
    CodeDetectionResult,
    CodeFileInput,
    DetectorFileResult,
    DetectorHealth,
    TextDetectionResult,
)
from skillproof.application.interfaces.detector import DetectorClient, DetectorError
from skillproof.config import Settings
from skillproof.domain.detection.entities import AiDetectionKind

logger = structlog.get_logger()

# Detector error codes after which the same input may succeed later.
RETRYABLE = {"model_unavailable", "inference_failed"}


class HttpDetectorClient(DetectorClient):
    def __init__(self, client: httpx.AsyncClient, settings: Settings) -> None:
        self._client = client
        self._urls = {
            AiDetectionKind.CODE: settings.detector_code_url.rstrip("/"),
            AiDetectionKind.TEXT: settings.detector_text_url.rstrip("/"),
        }
        self._token = settings.detector_service_token
        self._timeout = settings.detector_timeout_s

    async def detect_code(self, files: list[CodeFileInput]) -> CodeDetectionResult:
        body = {
            "kind": "code",
            "files": [{"path": f.path, "language": f.language, "content": f.content} for f in files],
        }
        data = await self._detect(AiDetectionKind.CODE, body)
        try:
            return CodeDetectionResult(
                probability=data["probability"],
                model_id=str(data["model_id"]),
                revision=str(data["revision"]),
                algorithm_version=str(data["algorithm_version"]),
                tokens=int(data.get("tokens") or 0),
                windows=int(data.get("windows") or 0),
                files=[
                    DetectorFileResult(
                        path=str(f["path"]),
                        language=str(f["language"]),
                        tokens=int(f.get("tokens") or 0),
                        windows=int(f.get("windows") or 0),
                        probability=f.get("probability"),
                    )
                    for f in data.get("files") or []
                ],
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise DetectorError("invalid_response", retryable=False) from exc

    async def detect_text(self, text: str) -> TextDetectionResult:
        data = await self._detect(AiDetectionKind.TEXT, {"kind": "text", "text": text})
        try:
            reason = data.get("truncation_reason")
            return TextDetectionResult(
                probability=data["probability"],
                model_id=str(data["model_id"]),
                revision=str(data["revision"]),
                algorithm_version=str(data["algorithm_version"]),
                chars_in=int(data["chars_in"]),
                chars_used=int(data["chars_used"]),
                tokens_total=int(data.get("tokens_total") or 0),
                tokens_used=int(data.get("tokens_used") or 0),
                windows=int(data.get("windows") or 0),
                truncated=bool(data.get("truncated")),
                truncation_reason=str(reason) if reason else None,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise DetectorError("invalid_response", retryable=False) from exc

    async def health(self, kind: AiDetectionKind) -> DetectorHealth:
        try:
            response = await self._client.get(f"{self._urls[kind]}/health", timeout=5)
            data = response.json()
        except httpx.HTTPError, ValueError:
            return DetectorHealth(status="error", reason="unreachable")
        if not isinstance(data, dict):
            return DetectorHealth(status="error", reason="invalid_response")
        return DetectorHealth(
            status=str(data.get("status") or ("ready" if response.status_code == 200 else "error")),
            model_id=data.get("model_id"),
            revision=data.get("revision"),
            algorithm_version=data.get("algorithm_version"),
            reason=data.get("reason"),
        )

    async def _detect(self, kind: AiDetectionKind, body: dict[str, Any]) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._token}"}
        request_id = structlog.contextvars.get_contextvars().get("request_id")
        if request_id:
            headers["X-Request-ID"] = str(request_id)
        try:
            response = await self._client.post(
                f"{self._urls[kind]}/v1/detect", json=body, headers=headers, timeout=self._timeout
            )
        except httpx.HTTPError as exc:
            logger.warning("detector_request_failed", kind=kind.value, error_type=type(exc).__name__)
            raise DetectorError("unavailable", retryable=True) from exc
        if response.status_code >= 400:
            code = _error_code(response)
            logger.warning("detector_request_rejected", kind=kind.value, status=response.status_code, code=code)
            retryable = code in RETRYABLE or response.status_code in {502, 503, 504}
            raise DetectorError(code, retryable=retryable)
        try:
            data = response.json()
        except ValueError as exc:
            raise DetectorError("invalid_response", retryable=False) from exc
        if not isinstance(data, dict):
            raise DetectorError("invalid_response", retryable=False)
        return data


def _error_code(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict) and body.get("code"):
        return str(body["code"])
    if response.status_code == 401:
        return "unauthorized"
    return f"http_{response.status_code}"
