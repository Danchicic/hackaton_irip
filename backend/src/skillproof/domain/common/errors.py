"""Domain errors. Each error carries a machine-readable ``code`` (``area.action.reason``)."""


class DomainError(Exception):
    """Base class for all expected business errors."""

    default_code = "error"

    def __init__(self, code: str | None = None, detail: str | None = None) -> None:
        self.code = code or self.default_code
        self.detail = detail or self.code
        super().__init__(self.detail)


class NotFoundError(DomainError):
    default_code = "not_found"


class AccessDeniedError(DomainError):
    default_code = "access.denied"


class AuthenticationError(DomainError):
    default_code = "auth.unauthorized"


class ConflictError(DomainError):
    default_code = "conflict"


class ValidationError(DomainError):
    """Business validation failure. ``fields`` maps a field name to a message."""

    default_code = "validation.failed"

    def __init__(
        self,
        code: str | None = None,
        detail: str | None = None,
        fields: dict[str, str] | None = None,
    ) -> None:
        super().__init__(code, detail)
        self.fields = fields or {}


class PayloadTooLargeError(DomainError):
    default_code = "file.too_large"


class UnsupportedMediaTypeError(DomainError):
    default_code = "file.unsupported_type"


class GoneError(DomainError):
    default_code = "gone"


class NotReadyError(DomainError):
    default_code = "not_ready"


class ExternalServiceError(DomainError):
    default_code = "external.unavailable"
