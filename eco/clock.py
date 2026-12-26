"""UTC persistence clock. Convert to local time only at presentation or scheduling boundaries."""

from datetime import UTC, datetime


def utc_now() -> datetime:
    return datetime.now(UTC)


def now() -> str:
    return utc_now().isoformat(timespec="milliseconds")
