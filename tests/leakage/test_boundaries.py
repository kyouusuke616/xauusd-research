from datetime import date

import pandas as pd
from fixtures.synthetic import synthetic_ticks

from xau.data.bars import build_session_bars
from xau.data.calendar import expected_sessions, session_close_utc


def test_tick_after_cut_never_changes_a_past_session() -> None:
    days = expected_sessions(date(2024, 1, 8), date(2024, 1, 12))
    ticks = synthetic_ticks(days)
    base = build_session_bars(ticks, 60)
    after = pd.Timestamp(session_close_utc(days[2])) + pd.Timedelta(seconds=1)
    extra = pd.DataFrame(
        [(after, 999.0, 1000.0, 1.0, 1.0, "synthetic:x")], columns=list(ticks.columns)
    )
    extra["ts_utc"] = extra["ts_utc"].astype("datetime64[ms, UTC]")
    altered = build_session_bars(
        pd.concat([ticks, extra]).sort_values("ts_utc").reset_index(drop=True), 60
    )
    pd.testing.assert_frame_equal(
        base.loc[: pd.Timestamp(days[2])], altered.loc[: pd.Timestamp(days[2])]
    )


def test_future_sessions_do_not_alter_past_bars() -> None:
    days = expected_sessions(date(2024, 1, 8), date(2024, 1, 19))
    full = build_session_bars(synthetic_ticks(days), 60)
    part = build_session_bars(synthetic_ticks(days[:5]), 60)
    pd.testing.assert_frame_equal(full.iloc[:5], part)
