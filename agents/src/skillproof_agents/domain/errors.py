"""Domain errors. The API layer maps them to HTTP responses."""


class DomainError(Exception):
    code = "error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code


class NotFoundError(DomainError):
    code = "not_found"


class ConflictError(DomainError):
    code = "conflict"


class InvalidInputError(DomainError):
    code = "invalid_input"


class DuplicateRunError(DomainError):
    """Raised by the run repository when (agent, idempotency_key) already exists."""

    code = "run.duplicate"
