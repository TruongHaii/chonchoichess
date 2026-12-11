"""The one error type that reaches a client. Anything else becomes INTERNAL without details."""
from __future__ import annotations


class AppError(Exception):
    def __init__(self, code: str, status: int, message: str, retryable: bool = False, **details):
        super().__init__(message)
        self.code, self.status, self.message, self.retryable, self.details = code, status, message, retryable, details
