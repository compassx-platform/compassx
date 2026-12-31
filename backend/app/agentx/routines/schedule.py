"""Parse AgentX routine schedules and compute the next run time."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException

_INTERVAL = re.compile(
    r"^every\s+(?:(\d+)\s+)?(minute|minutes|hour|hours|day|days)$",
    re.IGNORECASE,
)
_NAMED_INTERVALS = {
    "hourly": timedelta(hours=1),
    "daily": timedelta(days=1),
    "every minute": timedelta(minutes=1),
    "every hour": timedelta(hours=1),
    "every day": timedelta(days=1),
}
_MAX_CRON_MINUTES = 8 * 366 * 24 * 60
_MONTH_DAYS = {1: 31, 2: 29, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}


def invalid_schedule() -> None:
    raise HTTPException(status_code=400, detail="Schedule is invalid.")


def next_run_at(schedule: str, after: datetime, tz_name: str | None = None) -> datetime:
    parsed = parse_schedule(schedule)
    current = _as_utc(after)
    if parsed["kind"] == "interval":
        nxt = current + parsed["delta"]
        if nxt <= current:
            invalid_schedule()
        return nxt
    if not _cron_possible(parsed):
        invalid_schedule()
    local_tz = _tz(tz_name)
    candidate = current.replace(second=0, microsecond=0)
    if candidate <= current:
        candidate += timedelta(minutes=1)
    for _ in range(_MAX_CRON_MINUTES):
        local = candidate.astimezone(local_tz)
        if _cron_matches(local, parsed) and candidate > current:
            return candidate
        candidate += timedelta(minutes=1)
    invalid_schedule()


def parse_schedule(schedule: str) -> dict:
    if not isinstance(schedule, str):
        invalid_schedule()
    text = " ".join(schedule.strip().split())
    if not text:
        invalid_schedule()
    named = _NAMED_INTERVALS.get(text.lower())
    if named is not None:
        return {"kind": "interval", "delta": named}
    interval = _INTERVAL.fullmatch(text)
    if interval is not None:
        count_text, unit = interval.group(1), interval.group(2).lower()
        count = int(count_text) if count_text else 1
        if count < 1:
            invalid_schedule()
        if unit.startswith("minute"):
            delta = timedelta(minutes=count)
        elif unit.startswith("hour"):
            delta = timedelta(hours=count)
        else:
            delta = timedelta(days=count)
        return {"kind": "interval", "delta": delta}
    fields = text.split(" ")
    if len(fields) != 5:
        invalid_schedule()
    try:
        minutes = _parse_cron_field(fields[0], 0, 59)
        hours = _parse_cron_field(fields[1], 0, 23)
        days = _parse_cron_field(fields[2], 1, 31)
        months = _parse_cron_field(fields[3], 1, 12)
        weekdays = _parse_cron_field(fields[4], 0, 7)
    except (TypeError, ValueError):
        invalid_schedule()
    if 7 in weekdays:
        weekdays.add(0)
        weekdays.discard(7)
    parsed = {
        "kind": "cron",
        "minutes": minutes,
        "hours": hours,
        "days": days,
        "months": months,
        "weekdays": weekdays,
        "dom_star": fields[2] == "*",
        "dow_star": fields[4] == "*",
    }
    if not _cron_possible(parsed):
        invalid_schedule()
    return parsed


def _parse_cron_field(text: str, minimum: int, maximum: int) -> set[int]:
    values: set[int] = set()
    if not text:
        raise ValueError("empty cron field")
    for part in text.split(","):
        step = 1
        range_part = part
        if "/" in part:
            range_part, step_text = part.split("/", 1)
            step = int(step_text)
            if step < 1:
                raise ValueError("invalid cron step")
        if range_part == "*":
            start, end = minimum, maximum
        elif "-" in range_part:
            start_text, end_text = range_part.split("-", 1)
            start, end = int(start_text), int(end_text)
        else:
            start = end = int(range_part)
        if start < minimum or end > maximum or start > end:
            raise ValueError("cron value out of range")
        values.update(range(start, end + 1, step))
    if not values:
        raise ValueError("empty cron field")
    return values


def _cron_possible(parsed: dict) -> bool:
    if parsed["dom_star"] or not parsed["dow_star"]:
        return True
    return any(day <= _MONTH_DAYS[month] for month in parsed["months"] for day in parsed["days"])


def _cron_matches(local_dt: datetime, parsed: dict) -> bool:
    if local_dt.minute not in parsed["minutes"]:
        return False
    if local_dt.hour not in parsed["hours"]:
        return False
    if local_dt.month not in parsed["months"]:
        return False
    cron_dow = (local_dt.weekday() + 1) % 7
    day_ok = local_dt.day in parsed["days"]
    dow_ok = cron_dow in parsed["weekdays"]
    if parsed["dom_star"] and parsed["dow_star"]:
        return True
    if parsed["dom_star"]:
        return dow_ok
    if parsed["dow_star"]:
        return day_ok
    return day_ok or dow_ok


def _tz(name: str | None):
    if name is None or str(name).strip() == "":
        return ZoneInfo("UTC")
    try:
        return ZoneInfo(str(name))
    except (ZoneInfoNotFoundError, Exception):
        return ZoneInfo("UTC")


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
