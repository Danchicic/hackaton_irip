"""Errors returned to clients as ``{"code": ..., "detail": ...}``. Details never contain request content."""

from __future__ import annotations


class DetectorError(Exception):
    status_code = 500
    code = "inference_failed"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class KindMismatchError(DetectorError):
    status_code = 400
    code = "kind_mismatch"


class EmptyInputError(DetectorError):
    status_code = 422
    code = "empty_input"


class InvalidRequestError(DetectorError):
    status_code = 422
    code = "invalid_request"


class TooLargeError(DetectorError):
    status_code = 413
    code = "too_large"


class ModelUnavailableError(DetectorError):
    status_code = 503
    code = "model_unavailable"


class InferenceFailedError(DetectorError):
    status_code = 500
    code = "inference_failed"


class InferenceCancelledError(Exception):
    """Raised inside the worker thread when the request deadline has passed."""


class ModelCheckError(Exception):
    """Pinned files or model configuration do not match what the algorithm expects."""
