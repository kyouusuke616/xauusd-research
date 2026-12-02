"""24/5 XAUUSD session calendar: 17:00 America/New_York cut, weekdays only (see docs)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

NY = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")
CUT = time(17, 0)
CUT_SECONDS = 17 * 3600
SESSIONS_PER_YEAR = 260


class CalendarError(ValueError):
    """A timestamp or date violates the calendar rule."""


def _local(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    if index.tz is None:
        raise CalendarError("timestamps must be timezone-aware")
    return index.tz_convert(NY)


def _seconds_of_day(local: pd.DatetimeIndex) -> np.ndarray:
    return np.asarray(
        local.hour * 3600 + local.minute * 60 + local.second + local.microsecond / 1e6,
        dtype="float64",
    )


def assign_sessions(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Session date (naive, New York calendar) each timestamp belongs to.

    Session ``D`` covers ``(close(previous weekday), close(D)]``; a tick at exactly 17:00 belongs
    to the session closing at that instant, and weekend ticks roll to Monday.
    """
    local = _local(index)
    day = local.tz_localize(None).normalize()
    day = day + pd.to_timedelta((_seconds_of_day(local) > CUT_SECONDS).astype(int), unit="D")
    weekday = np.asarray(day.weekday)
    roll = np.where(weekday == 5, 2, np.where(weekday == 6, 1, 0))
    return day + pd.to_timedelta(roll, unit="D")


def session_date_of(ts: datetime) -> date:
    """Session date of a single timezone-aware timestamp."""
    return assign_sessions(pd.DatetimeIndex([ts]))[0].date()


def in_weekend_closure(index: pd.DatetimeIndex) -> np.ndarray:
    """True for timestamps in the closure Friday 17:00 (exclusive) to Sunday 17:00 (exclusive)."""
    local = _local(index)
    weekday = np.asarray(local.weekday)
    sec = _seconds_of_day(local)
    return np.asarray(
        ((weekday == 4) & (sec > CUT_SECONDS))
        | (weekday == 5)
        | ((weekday == 6) & (sec < CUT_SECONDS))
    )


def session_close_utc(session: date) -> datetime:
    """UTC instant of the 17:00 New York close of a weekday session."""
    if session.weekday() >= 5:
        raise CalendarError(f"{session} is not a weekday session")
    return datetime.combine(session, CUT, tzinfo=NY).astimezone(UTC)


def previous_session(session: date) -> date:
    if session.weekday() >= 5:
        raise CalendarError(f"{session} is not a weekday session")
    return session - timedelta(days=3 if session.weekday() == 0 else 1)


def expected_sessions(start: date, end: date) -> list[date]:
    """All weekdays in ``[start, end]``; gaps versus this set are validation errors."""
    if start > end:
        raise CalendarError("start after end")
    days = (start + timedelta(days=i) for i in range((end - start).days + 1))
    return [d for d in days if d.weekday() < 5]
