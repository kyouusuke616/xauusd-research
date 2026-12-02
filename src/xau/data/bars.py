"""Session close bars from validated ticks (no fill, no interpolation)."""

from __future__ import annotations

import pandas as pd

from xau.data.calendar import assign_sessions, session_close_utc
from xau.data.schema import ensure_valid

BAR_COLUMNS = ("close_mid", "close_ts_utc", "n_ticks", "stale_close")


def build_session_bars(ticks: pd.DataFrame, max_close_staleness_minutes: float) -> pd.DataFrame:
    """One row per session that has ticks; index is the session date.

    ``close_mid`` is the mid of the last tick at or before the session close. A close older than
    the staleness limit is flagged ``stale_close``. Sessions without ticks are absent: callers
    must reindex to the expected weekday set so that gaps stay explicit.
    """
    ensure_valid(ticks)
    sessions = assign_sessions(pd.DatetimeIndex(ticks["ts_utc"]))
    frame = ticks.assign(session=sessions)
    last = frame.groupby("session", sort=True).tail(1).set_index("session")
    counts = frame.groupby("session", sort=True).size()
    close_ts = pd.DatetimeIndex(last["ts_utc"])
    closes = pd.DatetimeIndex([session_close_utc(d.date()) for d in last.index])
    stale = (closes - close_ts) > pd.Timedelta(minutes=max_close_staleness_minutes)
    out = pd.DataFrame(
        {
            "close_mid": (last["bid"] + last["ask"]) / 2.0,
            "close_ts_utc": last["ts_utc"],
            "n_ticks": counts.astype("int64"),
            "stale_close": stale,
        },
        index=last.index,
    )
    out.index.name = "session_date"
    return out
