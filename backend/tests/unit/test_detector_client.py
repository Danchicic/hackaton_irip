"""HttpDetectorClient against the detector contract (spec 04): routing, token, parsing and error mapping."""

import json

import httpx
import pytest

from skillproof.application.dto.detection import CodeFileInput
from skillproof.application.interfaces.detector import DetectorError
from skillproof.config import Settings
from skillproof.domain.detection.entities import AiDetectionKind
from skillproof.infrastructure.agents.http_client import HttpAgentClient
from skillproof.infrastructure.detector.http_client import HttpDetectorClient

SETTINGS = Settings(
    detector_code_url="http://code.test",
    detector_text_url="http://text.test/",
    detector_service_token="secret-token",
    _env_file=None,  # type: ignore[call-arg]
)
CODE_RESPONSE = {
    "probability": 0.65,
    "model_id": "azherali/CodeGenDetect-CodeBert",
    "revision": "r" * 40,
    "algorithm_version": "codegen-1",
    "tokens": 400,
    "windows": 2,
    "files": [{"path": "a.py", "language": "python", "tokens": 400, "windows": 2, "probability": 0.65}],
}
TEXT_RESPONSE = {
    "probability": 0.1,
    "model_id": "toiletsandpaper/russian-ai-text-detector-modernbert",
    "revision": "t" * 40,
    "algorithm_version": "modernbert-1",
    "chars_in": 1000,
    "chars_used": 800,
    "tokens_total": 300,
    "tokens_used": 240,
    "windows": 3,
    "truncated": True,
    "truncation_reason": "max_chars",
}


def client(handler: httpx.MockTransport) -> tuple[HttpDetectorClient, httpx.AsyncClient]:
    http = httpx.AsyncClient(transport=handler)
    return HttpDetectorClient(http, SETTINGS), http


async def test_code_request_goes_to_the_code_detector_with_the_token() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=CODE_RESPONSE)

    detector, http = client(httpx.MockTransport(handle))
    async with http:
        result = await detector.detect_code([CodeFileInput(path="a.py", language="python", content="x = 1\n")])
    assert str(seen[0].url) == "http://code.test/v1/detect"
    assert seen[0].headers["authorization"] == "Bearer secret-token"
    assert json.loads(seen[0].content) == {
        "kind": "code",
        "files": [{"path": "a.py", "language": "python", "content": "x = 1\n"}],
    }
    assert (result.probability, result.tokens, result.files[0].path) == (0.65, 400, "a.py")


async def test_text_response_keeps_truncation() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://text.test/v1/detect"
        assert json.loads(request.content) == {"kind": "text", "text": "Текст"}
        return httpx.Response(200, json=TEXT_RESPONSE)

    detector, http = client(httpx.MockTransport(handle))
    async with http:
        result = await detector.detect_text("Текст")
    assert (result.chars_in, result.chars_used, result.truncated, result.truncation_reason) == (
        1000,
        800,
        True,
        "max_chars",
    )


@pytest.mark.parametrize(
    ("status", "code", "retryable"),
    [
        (503, "model_unavailable", True),
        (500, "inference_failed", True),
        (413, "too_large", False),
        (422, "empty_input", False),
        (400, "kind_mismatch", False),
    ],
)
async def test_errors_are_mapped_by_code(status: int, code: str, retryable: bool) -> None:
    detector, http = client(
        httpx.MockTransport(lambda _: httpx.Response(status, json={"code": code, "detail": "secret detail"}))
    )
    async with http:
        with pytest.raises(DetectorError) as error:
            await detector.detect_text("x")
    assert (error.value.code, error.value.retryable) == (code, retryable)


async def test_unauthorized_network_and_malformed_answers() -> None:
    detector, http = client(httpx.MockTransport(lambda _: httpx.Response(401)))
    async with http:
        with pytest.raises(DetectorError) as error:
            await detector.detect_text("x")
    assert (error.value.code, error.value.retryable) == ("unauthorized", False)

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    detector, http = client(httpx.MockTransport(down))
    async with http:
        with pytest.raises(DetectorError) as error:
            await detector.detect_text("x")
        health = await detector.health(AiDetectionKind.TEXT)
    assert (error.value.code, error.value.retryable) == ("unavailable", True)
    assert health.status == "error"

    detector, http = client(httpx.MockTransport(lambda _: httpx.Response(200, json={"probability": 0.5})))
    async with http:
        with pytest.raises(DetectorError) as error:
            await detector.detect_code([])
    assert (error.value.code, error.value.retryable) == ("invalid_response", False)


async def test_health_reports_loading() -> None:
    detector, http = client(
        httpx.MockTransport(lambda _: httpx.Response(503, json={"status": "loading", "reason": "downloading"}))
    )
    async with http:
        health = await detector.health(AiDetectionKind.CODE)
    assert (health.status, health.reason) == ("loading", "downloading")


async def test_agent_client_keeps_text_truncated() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"page_count": 3, "text": "abc", "outline": [], "text_truncated": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        from skillproof.application.dto.agents import FileLink

        inspection = await HttpAgentClient(http, SETTINGS).inspect_document(
            FileLink(url="http://s/x", sha256="0" * 64, content_type="text/plain", original_name="x.txt")
        )
    assert inspection.text_truncated is True
    assert inspection.text == "abc"
