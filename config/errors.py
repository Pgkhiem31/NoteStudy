"""Application exception hierarchy with safe Vietnamese user-facing messages."""

from __future__ import annotations


class NoteStudyError(Exception):
    """Base application error separating user-facing Vietnamese text from internal logs."""

    def __init__(
        self,
        user_message: str,
        *,
        log_message: str | None = None,
        status_code: int = 500,
    ) -> None:
        super().__init__(log_message or user_message)
        self.user_message = user_message
        self.log_message = log_message or "Application error"
        self.status_code = status_code


class ConfigurationError(NoteStudyError):
    """Raised when required backend service credentials or settings are missing."""

    def __init__(self, user_message: str, *, log_message: str | None = None) -> None:
        super().__init__(
            user_message,
            log_message=log_message or "Missing or invalid service configuration",
            status_code=500,
        )


class ValidationError(NoteStudyError):
    """Raised when user input or uploaded PDF fails validation."""

    def __init__(
        self,
        user_message: str,
        *,
        log_message: str | None = None,
        status_code: int = 400,
    ) -> None:
        super().__init__(
            user_message,
            log_message=log_message or "Input validation failed",
            status_code=status_code,
        )


class ExternalServiceError(NoteStudyError):
    """Raised when Gemini, Supabase, or Cohere fails after bounded retries/timeouts."""

    def __init__(
        self,
        user_message: str,
        *,
        log_message: str | None = None,
        status_code: int = 502,
    ) -> None:
        super().__init__(
            user_message,
            log_message=log_message or "Upstream service request failed",
            status_code=status_code,
        )
