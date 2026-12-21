"""Безопасные настройки локального прототипа."""

from __future__ import annotations

import os
from decimal import Decimal, InvalidOperation

DEFAULT_MAX_UPLOAD_MB = 10
DEFAULT_REVIEW_THRESHOLD = Decimal("5000")


def _positive_int(value: str | None, default: int) -> int:
    try:
        parsed = int(value) if value is not None else default
    except ValueError:
        return default
    return parsed if parsed > 0 else default


def _positive_decimal(value: str | None, default: Decimal) -> Decimal:
    if value is None:
        return default
    try:
        parsed = Decimal(value)
    except InvalidOperation:
        return default
    return parsed if parsed > 0 and parsed.is_finite() else default


MAX_UPLOAD_MB = _positive_int(os.getenv("RXB_MAX_UPLOAD_MB"), DEFAULT_MAX_UPLOAD_MB)
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
REVIEW_THRESHOLD = _positive_decimal(
    os.getenv("RXB_REVIEW_THRESHOLD"),
    DEFAULT_REVIEW_THRESHOLD,
)
