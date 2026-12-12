class DomainError(Exception):
    def __init__(self, code: str, message: str) -> None:
        """Initialize the object with explicit dependencies and validated state."""
        self.code = code
        self.message = message
        super().__init__(message)

    def __reduce__(self) -> tuple[type["DomainError"], tuple[str, str]]:
        """Preserve the public code and message when a worker serializes an exception."""
        return type(self), (self.code, self.message)
