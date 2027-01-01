"""Structured logging configuration with secret redaction."""

from __future__ import annotations

import json
import logging
import logging.config
import re
import sys
from datetime import UTC, datetime

_SENSITIVE_PATTERN = re.compile(
    r"(?i)(api_hash|api_id|password|passwd|phone_code|code|session|token|secret|authorization|cookie)"
    r"\s*[=:]\s*[^\s,&;]+"
)
_PHONE_PATTERN = re.compile(r"\+?\d[\d\s\-]{8,}\d")


def redact_secrets(text: str) -> str:
    """Hide probable credentials inside free-form log text."""
    cleaned = _SENSITIVE_PATTERN.sub(lambda match: f"{match.group(1)}=***", text)
    return _PHONE_PATTERN.sub("***", cleaned)


class SecretFilter(logging.Filter):
    """Redact secrets from formatted messages before they reach handlers."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:  # malformed record args must not break logging
            return True
        if record.args is None or (
            isinstance(record.args, tuple) and all(isinstance(arg, str) for arg in record.args)
        ):
            record.msg = redact_secrets(rendered)
            record.args = None
        elif isinstance(record.args, dict):
            record.msg = redact_secrets(rendered)
            record.args = None
        else:
            # Structured positional args (e.g. uvicorn access logs) are unpacked by their formatters,
            # so keep the tuple shape and redact only the string elements.
            record.args = tuple(
                redact_secrets(arg) if isinstance(arg, str) else arg for arg in record.args
            )
        return True


class JsonFormatter(logging.Formatter):
    """Minimal JSON formatter suitable for container log collectors."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO", json_output: bool = False) -> None:
    """Configure root logging once for any process type."""
    root = logging.getLogger()
    if getattr(root, "_jobagg_configured", False):
        root.setLevel(level.upper())
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(SecretFilter())
    if json_output:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
        )

    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("telethon").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").addFilter(SecretFilter())
    logging.getLogger("uvicorn.error").addFilter(SecretFilter())
    root._jobagg_configured = True  # type: ignore[attr-defined]


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)

