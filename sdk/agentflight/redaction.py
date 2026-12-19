"""Conservative default redaction for event keys and common secret strings."""

from __future__ import annotations

import re
from typing import Any

SENSITIVE_KEY = re.compile(
    r"(?:password|passwd|secret|token|api[_-]?key|authorization|cookie|"
    r"email|phone|ssn|social[_-]?security|address|first[_-]?name|last[_-]?name|"
    r"full[_-]?name|date[_-]?of[_-]?birth|birthdate|dob|credit[_-]?card|card[_-]?number)",
    re.IGNORECASE,
)
SECRET_VALUE = re.compile(
    r"(?i)(?:bearer\s+)[A-Za-z0-9._~+/-]+=*|"
    r"(?:sk-[A-Za-z0-9_-]{12,}|sk_(?:live|test)_[A-Za-z0-9]{12,})|"
    r"(?:gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{15,})|"
    r"(?:eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})|"
    r"(?:-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----)"
)
EMAIL_VALUE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
REDACTED = "[REDACTED]"


def redact(value: Any) -> tuple[Any, bool]:
    """Return redacted JSON-compatible content and whether any value changed."""
    changed = False

    def visit(item: Any, key: str | None = None) -> Any:
        nonlocal changed
        if key is not None and SENSITIVE_KEY.search(key):
            changed = changed or item is not None
            return REDACTED if item is not None else None
        if isinstance(item, dict):
            return {
                str(child_key): visit(child, str(child_key))
                for child_key, child in item.items()
            }
        if isinstance(item, list):
            return [visit(child) for child in item]
        if isinstance(item, str):
            sanitized = SECRET_VALUE.sub(REDACTED, item)
            sanitized = EMAIL_VALUE.sub(REDACTED, sanitized)
            if sanitized != item:
                changed = True
            return sanitized
        return item

    return visit(value), changed
