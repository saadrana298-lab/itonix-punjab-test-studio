"""Timezone-aware UTC storage helpers and Asia/Karachi display formatting.

PostgreSQL stores native TIMESTAMPTZ values in UTC; SQLite stores normalized
ISO-8601 UTC strings (``YYYY-MM-DDTHH:MM:SS.ffffff+00:00``) so lexical order
matches chronological order identically across both drivers.
"""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc
try:
    KARACHI_TZ = ZoneInfo("Asia/Karachi")
except ZoneInfoNotFoundError:
    KARACHI_TZ = timezone(timedelta(hours=5), name="PKT")


def utc_now() -> datetime:
    """Return the current timezone-aware UTC datetime."""
    return datetime.now(UTC)


def to_utc_iso(value) -> str | None:
    """Serialize a datetime (or ISO string) into canonical UTC ISO-8601 text."""
    if value is None:
        return None
    dt = parse_utc(value)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")


def parse_utc(value) -> datetime | None:
    """Parse a Postgres datetime or SQLite ISO-8601 UTC string into UTC datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def db_timestamp(dt: datetime | None, postgres: bool):
    """Return a driver-appropriate UTC timestamp value for SQL parameters."""
    if dt is None:
        return None
    utc_dt = parse_utc(dt)
    return utc_dt if postgres else to_utc_iso(utc_dt)


def format_display_time(value, tz_name: str = "Asia/Karachi") -> str:
    """Format a UTC timestamp for human display (Asia/Karachi by default)."""
    dt = parse_utc(value)
    if dt is None:
        return "—"
    try:
        tz = ZoneInfo(tz_name) if tz_name else KARACHI_TZ
    except ZoneInfoNotFoundError:
        tz = KARACHI_TZ
    local_dt = dt.astimezone(tz)
    return local_dt.strftime("%d %b %Y, %I:%M %p PKT" if tz == KARACHI_TZ else "%d %b %Y, %I:%M %p %Z")
