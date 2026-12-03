"""Time. Everything tally stores is UTC, to the millisecond."""

from __future__ import annotations

from datetime import date, datetime, time, timezone


def now() -> datetime:
    t = datetime.now(timezone.utc)
    return t.replace(microsecond=t.microsecond - t.microsecond % 1000)


def iso(t: datetime) -> str:
    """2026-11-16T09:30:00.123Z"""
    t = t.astimezone(timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def parse_instant(value: str) -> datetime:
    """A date (midnight UTC) or a timestamp with an explicit offset. Raises ValueError otherwise."""
    if len(value) == 10:
        return datetime.combine(date.fromisoformat(value), time(0), tzinfo=timezone.utc)
    t = datetime.fromisoformat(value)
    if t.tzinfo is None:
        raise ValueError("timestamp needs an offset, e.g. Z")
    return t.astimezone(timezone.utc)
