"""SYNTHETIC fixtures: seeded random data with no market information. Source is `synthetic:*`."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from xau.data.calendar import expected_sessions, session_close_utc

SYNTHETIC_SOURCE = "synthetic:seeded-gaussian"


def synthetic_closes(n: int = 400, seed: int = 7) -> pd.Series:
    """SYNTHETIC consecutive-weekday close series (arbitrary level; not gold prices)."""
    rng = np.random.default_rng(seed)
    days = expected_sessions(date(2000, 1, 3), date(2003, 12, 31))[:n]
    prices = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.01, n)))
    return pd.Series(prices, index=pd.DatetimeIndex(days), name="close")


def synthetic_ticks(sessions: list[date], per_session: int = 6, seed: int = 11) -> pd.DataFrame:
    """SYNTHETIC ticks: `per_session` quotes per session ending exactly at the 17:00 NY close."""
    rng = np.random.default_rng(seed)
    rows = []
    for d in sessions:
        close = pd.Timestamp(session_close_utc(d))
        for k in range(per_session):
            ts = close - pd.Timedelta(minutes=30 * (per_session - 1 - k))
            mid = 100.0 + rng.normal(0, 1)
            rows.append((ts, mid - 0.1, mid + 0.1, 1.0, 1.0, SYNTHETIC_SOURCE))
    cols = ["ts_utc", "bid", "ask", "bid_volume", "ask_volume", "source"]
    frame = pd.DataFrame(rows, columns=cols)
    frame["ts_utc"] = pd.to_datetime(frame["ts_utc"], utc=True).astype("datetime64[ms, UTC]")
    return frame


def synthetic_bi5(records: list[tuple[int, int, int, float, float]]) -> bytes:
    """SYNTHETIC `.bi5` payload: (ms_offset, ask_int, bid_int, ask_vol, bid_vol) records."""
    import lzma
    import struct

    body = b"".join(struct.pack(">IIIff", *r) for r in records)
    return lzma.compress(body) if body else b""
