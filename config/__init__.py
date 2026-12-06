"""Configuration, structured logging, and shared domain errors for NoteStudy."""

from config.errors import (
    ConfigurationError,
    ExternalServiceError,
    NoteStudyError,
    ValidationError,
)
from config.logging import get_logger, log_stage_event
from config.settings import Settings, get_settings

__all__ = [
    "ConfigurationError",
    "ExternalServiceError",
    "NoteStudyError",
    "Settings",
    "ValidationError",
    "get_logger",
    "get_settings",
    "log_stage_event",
]
