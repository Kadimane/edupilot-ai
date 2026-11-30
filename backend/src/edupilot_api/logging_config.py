"""Structured logging setup with request-local correlation."""

import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_context: ContextVar[str] = ContextVar("request_id", default="-")
STRUCTURED_LOG_FIELDS = (
    "model",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "provider_duration_ms",
    "provider_call_number",
    "assistant_duration_ms",
    "outcome",
    "error_type",
)


class RequestIdFilter(logging.Filter):
    """Attach the current asynchronous request ID to each log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_context.get()
        return True


class JsonFormatter(logging.Formatter):
    """Format log records as compact JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        for field in STRUCTURED_LOG_FIELDS:
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        return json.dumps(payload, ensure_ascii=True)


def configure_logging(level: str) -> None:
    """Install the application's structured root logging handler."""
    root_logger = logging.getLogger()
    root_logger.setLevel(level.upper())
    root_logger.handlers[:] = [
        handler for handler in root_logger.handlers if handler.get_name() != "edupilot-json"
    ]
    handler = logging.StreamHandler()
    handler.set_name("edupilot-json")
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(JsonFormatter())
    root_logger.addHandler(handler)
