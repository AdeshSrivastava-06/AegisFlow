from datetime import datetime, timezone
import json
import logging
import re
from typing import Any

_SECRET_PATTERN = re.compile(
    r"(af_(?:live|admin|test)_[A-Za-z0-9_\-]+|hf_[A-Za-z0-9]{10,}|Bearer\s+[A-Za-z0-9_\-\.]+)",
    re.IGNORECASE,
)


def redact_secrets(text: str) -> str:
    return _SECRET_PATTERN.sub("[REDACTED]", text)


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line structured JSON with trace_id/agent_id and secret redaction."""

    _EXTRA_FIELDS = (
        "trace_id",
        "agent_id",
        "workspace_id",
        "action_name",
        "decision",
        "method",
        "path",
        "status_code",
        "latency_ms",
    )

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
        }
        for key in self._EXTRA_FIELDS:
            val = getattr(record, key, None)
            if val is not None:
                payload[key] = redact_secrets(str(val)) if isinstance(val, str) else val
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger("aegisflow")
    logger.setLevel(level)
    if not any(isinstance(getattr(h, "formatter", None), JsonLogFormatter) for h in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        logger.addHandler(handler)
    logger.propagate = False
    return logger
