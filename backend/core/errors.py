class DomainError(Exception):
    def __init__(self, code: str, message: str) -> None:
        """Initialize the object with explicit dependencies and validated state."""
        self.code = code
        self.message = message
        super().__init__(message)
