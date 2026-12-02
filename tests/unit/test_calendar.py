from datetime import date

import pandas as pd
import pytest

from xau.data.calendar import (
    CalendarError,
    assign_sessions,
    expected_sessions,
    in_weekend_closure,
    previous_session,
    session_close_utc,
    session_date_of,
)


def ts(s: str) -> pd.Timestamp:
    return pd.Timestamp(s, tz="UTC")


def test_close_in_winter_and_summer_utc() -> None:
    assert session_close_utc(date(2024, 1, 10)).hour == 22  # EST, UTC-5
    assert session_close_utc(date(2024, 7, 10)).hour == 21  # EDT, UTC-4


def test_tick_at_exact_cut_belongs_to_closing_session() -> None:
    assert session_date_of(ts("2024-01-10 22:00:00").to_pydatetime()) == date(2024, 1, 10)
    assert session_date_of(ts("2024-01-10 22:00:01").to_pydatetime()) == date(2024, 1, 11)


def test_summer_cut_moves_one_hour_earlier_in_utc() -> None:
    assert session_date_of(ts("2024-07-10 21:00:00").to_pydatetime()) == date(2024, 7, 10)
    assert session_date_of(ts("2024-07-10 21:00:01").to_pydatetime()) == date(2024, 7, 11)


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        ("2024-03-08 22:00:00", date(2024, 3, 8)),  # Fri before spring-forward, EST
        ("2024-03-08 22:00:01", date(2024, 3, 11)),  # after Friday close -> Monday
        ("2024-03-10 22:30:00", date(2024, 3, 11)),  # Sunday evening reopening (EDT) -> Monday
        ("2024-03-11 21:00:00", date(2024, 3, 11)),  # Monday cut after DST start (EDT)
        ("2024-11-01 21:00:01", date(2024, 11, 4)),  # Fri after close -> Monday
        ("2024-11-04 22:00:00", date(2024, 11, 4)),  # Monday cut after DST end (EST)
        ("2024-11-04 22:00:01", date(2024, 11, 5)),
    ],
)
def test_dst_transitions_and_weekend_roll(moment: str, expected: date) -> None:
    assert session_date_of(ts(moment).to_pydatetime()) == expected


def test_weekend_closure_flags() -> None:
    idx = pd.DatetimeIndex(
        [
            ts("2024-01-12 22:00:00"),  # Fri 17:00 EST: open (exact close)
            ts("2024-01-12 22:00:01"),  # closed
            ts("2024-01-13 12:00:00"),  # Saturday: closed
            ts("2024-01-14 21:59:59"),  # Sunday before 17:00 EST: closed
            ts("2024-01-14 22:00:00"),  # Sunday 17:00 EST: reopened
        ]
    )
    assert list(in_weekend_closure(idx)) == [False, True, True, True, False]


def test_naive_timestamps_rejected() -> None:
    with pytest.raises(CalendarError):
        assign_sessions(pd.DatetimeIndex(["2024-01-10 12:00"]))


def test_weekend_sessions_rejected_and_previous_session() -> None:
    with pytest.raises(CalendarError):
        session_close_utc(date(2024, 1, 13))
    assert previous_session(date(2024, 1, 15)) == date(2024, 1, 12)
    assert previous_session(date(2024, 1, 10)) == date(2024, 1, 9)


def test_expected_sessions_are_weekdays_only() -> None:
    days = expected_sessions(date(2024, 1, 5), date(2024, 1, 9))
    assert days == [date(2024, 1, 5), date(2024, 1, 8), date(2024, 1, 9)]
