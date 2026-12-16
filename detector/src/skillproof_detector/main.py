"""HTTP API: ``GET /health`` and ``POST /v1/detect``.

Run: ``uvicorn skillproof_detector.main:create_app --factory --port 8200``.
"""

from __future__ import annotations

import hmac
import logging
import os
import re
import threading
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Literal

os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")  # before anything imports onnxruntime
# Plain HTTP downloads (per-read timeouts, resume). The hf-xet path was observed to hang without progress.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from skillproof_detector.code_detector import CodeDetector, CodeFile
from skillproof_detector.errors import (
    DetectorError,
    EmptyInputError,
    InferenceFailedError,
    InvalidRequestError,
    KindMismatchError,
    TooLargeError,
)
from skillproof_detector.logs import configure_logging, log
from skillproof_detector.service import Detector, DetectorService, Loader, SelfTest
from skillproof_detector.settings import Settings
from skillproof_detector.text_detector import TextDetector, TruncationReason

# --- request / response models --------------------------------------------------------------------------------


class CodeFileIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    path: str = Field(min_length=1, max_length=4096)
    language: Literal["python", "java", "cpp"]
    content: str


class CodeRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: Literal["code"]
    files: list[CodeFileIn]


class TextRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: Literal["text"]
    text: str


DetectRequest = TypeAdapter(Annotated[CodeRequest | TextRequest, Field(discriminator="kind")])


class ModelInfo(BaseModel):
    probability: float
    model_id: str
    revision: str
    algorithm_version: str


class CodeFileOut(BaseModel):
    path: str
    language: str
    tokens: int
    windows: int
    probability: float | None


class CodeResponse(ModelInfo):
    tokens: int
    windows: int
    files: list[CodeFileOut]


class TextResponse(ModelInfo):
    chars_in: int
    chars_used: int
    tokens_total: int
    tokens_used: int
    windows: int
    truncated: bool
    truncation_reason: TruncationReason | None


# --- helpers ----------------------------------------------------------------------------------------------------

_REQUEST_ID = re.compile(r"[A-Za-z0-9._:-]{1,128}")


def _request_id(request: Request) -> str:
    candidate = request.headers.get("x-request-id", "")
    return candidate if _REQUEST_ID.fullmatch(candidate) else uuid.uuid4().hex


def _error(exc: DetectorError, request_id: str) -> JSONResponse:
    return JSONResponse(
        {"code": exc.code, "detail": exc.detail}, status_code=exc.status_code, headers={"X-Request-ID": request_id}
    )


def _authorized(request: Request, token: str) -> bool:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    return bool(token) and scheme.lower() == "bearer" and hmac.compare_digest(value.strip().encode(), token.encode())


def _check_limits(body: CodeRequest | TextRequest, settings: Settings) -> None:
    if isinstance(body, CodeRequest):
        if not body.files:
            raise EmptyInputError("no files to analyse")
        if len(body.files) > settings.max_files:
            raise TooLargeError(f"too many files: limit is {settings.max_files}")
        total = sum(len(f.content) for f in body.files)
    else:
        total = len(body.text)
    if total > settings.max_total_chars:
        raise TooLargeError(f"too many characters: limit is {settings.max_total_chars}")


def _real_loader(settings: Settings) -> Detector:
    from skillproof_detector.loaders import load_detector

    token = settings.hf_token.get_secret_value() if settings.hf_token else None
    return load_detector(
        settings.model, hf_token=token, num_threads=settings.num_threads, batch_size=settings.batch_size
    )


def _real_self_test(detector: Detector) -> float:
    from skillproof_detector.loaders import self_test

    return self_test(detector)


# --- app --------------------------------------------------------------------------------------------------------


def create_app(
    settings: Settings | None = None, loader: Loader | None = None, self_test: SelfTest | None = None
) -> FastAPI:
    settings = settings or Settings()  # type: ignore[call-arg]
    configure_logging(settings.log_level)
    service = DetectorService(settings, loader or _real_loader, self_test or _real_self_test)
    pinned = service.pinned

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        service.start()
        yield
        service.stop()

    app = FastAPI(title="SkillProof detector", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.service = service

    @app.get("/health")
    async def health() -> JSONResponse:
        payload: dict[str, object] = {
            "status": service.status,
            "model": pinned.kind,
            "model_id": pinned.model_id,
            "revision": pinned.revision,
            "algorithm_version": pinned.algorithm_version,
        }
        if service.status == "ready":
            return JSONResponse(payload)
        payload["reason"] = service.reason
        return JSONResponse(payload, status_code=503)

    @app.post("/v1/detect")
    async def detect(request: Request) -> JSONResponse:
        request_id = _request_id(request)
        started = time.monotonic()
        if not _authorized(request, settings.service_token.get_secret_value()):
            log("detect.unauthorized", logging.WARNING, request_id=request_id, model=pinned.kind)
            return JSONResponse(
                {"code": "unauthorized", "detail": "missing or invalid bearer token"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer", "X-Request-ID": request_id},
            )
        try:
            declared = request.headers.get("content-length")
            if declared is not None and declared.isdigit() and int(declared) > settings.max_body_bytes:
                raise TooLargeError("request body is too large")
            raw = await request.body()
            if len(raw) > settings.max_body_bytes:
                raise TooLargeError("request body is too large")
            try:
                body = DetectRequest.validate_json(raw)
            except ValidationError as exc:
                fields = sorted({".".join(str(p) for p in err["loc"]) for err in exc.errors()})
                raise InvalidRequestError(f"invalid request body: {', '.join(fields) or 'json'}") from exc
            if body.kind != pinned.kind:
                raise KindMismatchError(f"this detector serves kind '{pinned.kind}', got '{body.kind}'")
            _check_limits(body, settings)
            response = await _infer(body)
        except DetectorError as exc:
            log(
                "detect.rejected",
                logging.WARNING if exc.status_code < 500 else logging.ERROR,
                request_id=request_id,
                model=pinned.kind,
                code=exc.code,
                status=exc.status_code,
                duration_s=round(time.monotonic() - started, 3),
            )
            return _error(exc, request_id)
        except Exception:
            logging.getLogger("skillproof_detector").exception(
                "detect.failed", extra={"fields": {"request_id": request_id, "model": pinned.kind}}
            )
            return _error(InferenceFailedError("inference failed"), request_id)

        log(
            "detect.done",
            request_id=request_id,
            model=pinned.kind,
            duration_s=round(time.monotonic() - started, 3),
            **_counts(response),
        )
        return JSONResponse(response.model_dump(mode="json"), headers={"X-Request-ID": request_id})

    async def _infer(body: CodeRequest | TextRequest) -> CodeResponse | TextResponse:
        info = {"model_id": pinned.model_id, "revision": pinned.revision, "algorithm_version": pinned.algorithm_version}
        if isinstance(body, CodeRequest):
            files = [CodeFile(path=f.path, language=f.language, content=f.content) for f in body.files]

            def run_code(detector: Detector, cancel: threading.Event) -> CodeResponse:
                assert isinstance(detector, CodeDetector)
                result = detector.detect(files, cancel)
                return CodeResponse(
                    probability=result.probability,
                    tokens=result.tokens,
                    windows=result.windows,
                    files=[CodeFileOut.model_validate(f, from_attributes=True) for f in result.files],
                    **info,
                )

            return await service.run(run_code)

        text = body.text

        def run_text(detector: Detector, cancel: threading.Event) -> TextResponse:
            assert isinstance(detector, TextDetector)
            result = detector.detect(text, cancel)
            return TextResponse(
                probability=result.probability,
                chars_in=result.chars_in,
                chars_used=result.chars_used,
                tokens_total=result.tokens_total,
                tokens_used=result.tokens_used,
                windows=result.windows,
                truncated=result.truncated,
                truncation_reason=result.truncation_reason,
                **info,
            )

        return await service.run(run_text)

    return app


def _counts(response: CodeResponse | TextResponse) -> dict[str, object]:
    if isinstance(response, CodeResponse):
        return {"files": len(response.files), "tokens": response.tokens, "windows": response.windows}
    return {
        "chars_in": response.chars_in,
        "tokens_total": response.tokens_total,
        "tokens_used": response.tokens_used,
        "windows": response.windows,
        "truncation_reason": response.truncation_reason,
    }
