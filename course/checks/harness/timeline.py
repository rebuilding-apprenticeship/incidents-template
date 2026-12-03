"""Timestamped things: timeline tables, channel lines, header fields, time zones.

Times can be HH:MM, HH:MM:SS or ISO 8601 (2026-10-05T14:32:00Z). A timeline that passes midnight
is fine: a time more than 12 hours earlier than the one before it counts as the next day.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

from harness import markdown as md

TIME = re.compile(
    r"(?<![\d:])(?:(\d{4}-\d{2}-\d{2})[T ])?([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})?(?![\d:])"
)
DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
TYPES = ("observation", "hypothesis", "decision", "action", "comms", "inject")
DAY = 24 * 3600


@dataclass
class Entry:
    seconds: int  # seconds since midnight of the first entry's day (rollover applied by order())
    raw_time: str
    text: str
    cells: dict[str, str] = field(default_factory=dict)
    line: int = 0
    kind: str = ""

    @property
    def hhmm(self) -> str:
        s = self.seconds % DAY
        return f"{s // 3600:02d}:{s % 3600 // 60:02d}"


def parse_time(s: str) -> tuple[int, str] | None:
    """(seconds since midnight, matched text) for the first time in s, or None."""
    m = TIME.search(s or "")
    if not m:
        return None
    h, mi, se = int(m.group(2)), int(m.group(3)), int(m.group(4) or 0)
    return h * 3600 + mi * 60 + se, m.group(0)


def leading_time(s: str) -> tuple[int, str] | None:
    """A time only if it starts the text (after brackets, list markers or bold)."""
    m = re.match(r"^[\s>*_`\-+\[(]*(.*)$", s or "")
    rest = m.group(1) if m else ""
    t = parse_time(rest[:32])
    if t and rest.find(t[1]) == 0:
        return t
    return None


def header(text: str) -> dict[str, str]:
    """`**Key:** value` pairs anywhere in the text (several per line allowed), keyed by md.norm(key)."""
    out: dict[str, str] = {}
    for line in md.strip_comments(text).splitlines():
        for m in re.finditer(r"\*\*\s*([^*]+?)\s*:?\s*\*\*\s*:?\s*([^*]*)", line):
            key = md.norm(m.group(1))
            if key and key not in out:
                out[key] = m.group(2).strip()
    return out


def field_value(fields: dict[str, str], *keys: str) -> str:
    """The value of the first key that matches exactly, else the first whose name contains a key."""
    for k in keys:
        if md.norm(k) in fields:
            return fields[md.norm(k)]
    for k in keys:
        for name, value in fields.items():
            if md.norm(k) in name:
                return value
    return ""


def placeholder(value: str) -> bool:
    v = (value or "").strip().strip("*_`").strip()
    return (
        not v
        or bool(md.PLACEHOLDER.match(v))
        or bool(re.search(r"<[^>]*>", v))
        or bool(re.search(r"\b(YYYY|HH:MM|TBD|TODO|XXX)\b", v))
    )


def parse_date(value: str) -> dt.date | None:
    m = DATE.search(value or "")
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def parse_tz(value: str) -> dt.tzinfo | None:
    v = (value or "").strip()
    if placeholder(v):
        return None
    if re.fullmatch(r"(?i)(utc|gmt|z)", v):
        return dt.timezone.utc
    m = re.fullmatch(r"(?i)(?:utc|gmt)?\s*([+-])(\d{1,2})(?::?(\d{2}))?", v)
    if m:
        delta = dt.timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0))
        return dt.timezone(delta if m.group(1) == "+" else -delta)
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(v.split()[0])
    except Exception:  # noqa: BLE001 (unknown names, missing tzdata)
        return None


def to_utc(day: dt.date, seconds: int, tz: dt.tzinfo) -> dt.datetime:
    local = dt.datetime.combine(day, dt.time()) + dt.timedelta(seconds=seconds)
    return local.replace(tzinfo=tz).astimezone(dt.timezone.utc)


def from_utc(t: dt.datetime, day: dt.date, tz: dt.tzinfo) -> int:
    """seconds since local midnight of `day` for UTC instant t."""
    start = dt.datetime.combine(day, dt.time()).replace(tzinfo=tz)
    return int((t - start).total_seconds())


def table_entries(text: str, need: str = "time") -> tuple[list[Entry], list[str]]:
    """Rows of the first table that has a `need` column. Returns (entries, problems for rows without a time)."""
    lines = md.strip_comments(text).splitlines()
    problems: list[str] = []
    header_cells: list[str] | None = None
    entries: list[Entry] = []
    for i, raw in enumerate(lines, 1):
        s = raw.strip()
        is_row = s.startswith("|")
        cells = [c.strip() for c in s.strip("|").split("|")]
        if header_cells is None:
            names = [md.norm(c) for c in cells]
            if is_row and need in names:
                header_cells = names
            continue
        if not is_row:
            if not s:
                continue
            break
        if re.fullmatch(r"\|?[\s:|-]+\|?", s):
            continue
        row = {h: (cells[k] if k < len(cells) else "") for k, h in enumerate(header_cells)}
        if all(placeholder(v) for v in row.values()):
            continue
        t = parse_time(row.get(need, ""))
        if t is None:
            problems.append(f"line {i}: no time in the {need.title()} column ({row.get(need, '')!r})")
            continue
        text_cell = " ".join(v for k, v in row.items() if k != need)
        entries.append(Entry(t[0], t[1], text_cell, row, i))
    return entries, problems


def line_entries(text: str) -> list[Entry]:
    """Lines that start with a time: `- [14:32] name: message`, `14:32 text`, `[14:32:05] STATUS: …`."""
    out = []
    in_fence = False
    for i, raw in enumerate(md.strip_comments(text).splitlines(), 1):
        if raw.strip().startswith("```"):
            in_fence = not in_fence
        t = leading_time(raw)
        if t:
            rest = raw.split(t[1], 1)[1].lstrip("]) -–:\t")
            if rest and not placeholder(rest):
                out.append(Entry(t[0], t[1], rest.strip(), {}, i))
    return out


def order(entries: list[Entry]) -> list[str]:
    """Apply midnight rollover in place; return problems for entries earlier than the one before."""
    problems, offset, prev = [], 0, None
    for e in entries:
        s = e.seconds + offset
        if prev is not None and s < prev - 12 * 3600:
            offset += DAY
            s += DAY
        if prev is not None and s < prev:
            problems.append(f"line {e.line}: {e.raw_time} comes after a later time ({_hhmm(prev)})")
        e.seconds = s
        prev = max(prev or s, s)
    return problems


def gaps(entries: list[Entry], start: int | None = None) -> list[tuple[int, int]]:
    """(from, to) pairs, in seconds, between consecutive entries (and from `start` to the first)."""
    points = ([start] if start is not None else []) + [e.seconds for e in entries]
    return [(a, b) for a, b in zip(points, points[1:])]


def _hhmm(s: int) -> str:
    s %= DAY
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}"


hhmm = _hhmm


def minutes(seconds: float) -> str:
    return f"{seconds / 60:.0f} min"
