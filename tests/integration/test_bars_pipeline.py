from datetime import date

import pandas as pd
from fixtures.synthetic import synthetic_ticks

from xau.data.bars import build_session_bars
from xau.data.calendar import expected_sessions, session_close_utc
from xau.features.core import build_features


def test_bars_one_row_per_session_with_close_at_cut() -> None:
    days = expected_sessions(date(2024, 3, 4), date(2024, 3, 15))  # spans US DST start
    ticks = synthetic_ticks(days)
    bars = build_session_bars(ticks, max_close_staleness_minutes=60)
    assert list(bars.index.date) == days
    assert (bars["n_ticks"] == 6).all() and not bars["stale_close"].any()
    for d in days:
        assert bars.loc[pd.Timestamp(d), "close_ts_utc"] == session_close_utc(d)


def test_stale_close_flagged_not_filled() -> None:
    days = expected_sessions(date(2024, 1, 8), date(2024, 1, 10))
    ticks = synthetic_ticks(days)
    last = ticks[ticks["ts_utc"] == pd.Timestamp(session_close_utc(days[1]))].index
    ticks = ticks.drop(last)  # last quote now 30 min before the cut
    bars = build_session_bars(ticks, max_close_staleness_minutes=10)
    assert bool(bars["stale_close"].iloc[1]) and not bool(bars["stale_close"].iloc[0])


def test_missing_session_stays_explicit_through_features() -> None:
    days = expected_sessions(date(2024, 1, 8), date(2024, 2, 23))
    ticks = synthetic_ticks([d for d in days if d != date(2024, 1, 24)])
    bars = build_session_bars(ticks, 60)
    close = bars["close_mid"].reindex(pd.DatetimeIndex(days))
    feats = build_features(close)
    gap = pd.Timestamp(2024, 1, 24)
    assert pd.isna(feats.loc[gap, "log_return"])
    assert pd.isna(feats.loc[gap + pd.offsets.BDay(1), "log_return"])
