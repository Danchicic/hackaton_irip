class AgentRunError(Exception):
    """Run-level failure with a machine-readable code (sent as SSE `error`)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
