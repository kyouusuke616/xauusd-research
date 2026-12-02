"""Dukascopy hourly ``.bi5`` tick files: URL scheme, fetching and decoding.

Format assumptions (verified in the Phase 1 sample audit, not here): each file covers one UTC
hour, is LZMA-compressed, and holds 20-byte big-endian records ``(uint32 ms_offset, uint32 ask,
uint32 bid, float32 ask_volume, float32 bid_volume)``. Prices are integers scaled by a point
factor that the caller must supply and the manifest records. A zero-byte file is an hour with no
ticks. The month in the URL is zero-based.
"""

from __future__ import annotations

import lzma
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime

import numpy as np
import pandas as pd

from xau.data.schema import TICK_COLUMNS

BASE_URL = "https://datafeed.dukascopy.com/datafeed"
RECORD_DTYPE = np.dtype(
    [("ms", ">u4"), ("ask", ">u4"), ("bid", ">u4"), ("av", ">f4"), ("bv", ">f4")]
)

# Returns raw bytes, or None when the source reports the file as absent (HTTP 404).
Fetcher = Callable[[str], bytes | None]


class DecodeError(ValueError):
    """A ``.bi5`` payload is corrupt or not a whole number of records."""


def hour_relpath(instrument: str, hour: datetime) -> str:
    """Source-relative path of an hourly file (zero-based month, as the provider uses)."""
    month = hour.month - 1
    return f"{instrument}/{hour.year:04d}/{month:02d}/{hour.day:02d}/{hour.hour:02d}h_ticks.bi5"


def hour_url(instrument: str, hour: datetime) -> str:
    return f"{BASE_URL}/{hour_relpath(instrument, hour)}"


def http_fetcher(timeout: float = 30.0) -> Fetcher:
    """Real-network fetcher (never used by tests). Non-404 errors propagate: no silent gaps."""

    def fetch(url: str) -> bytes | None:
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310
                data: bytes = response.read()
                return data
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise

    return fetch


def decode_bi5(raw: bytes, hour_start: datetime, price_scale: float, source: str) -> pd.DataFrame:
    """Decode one hourly payload into the canonical tick table; nothing is repaired or dropped."""
    if hour_start.tzinfo is None:
        raise DecodeError("hour_start must be timezone-aware")
    if price_scale <= 0:
        raise DecodeError("price_scale must be positive")
    if not raw:
        return _empty()
    try:
        payload = lzma.decompress(raw)
    except lzma.LZMAError as exc:
        raise DecodeError(f"LZMA decompression failed: {exc}") from exc
    if len(payload) % RECORD_DTYPE.itemsize:
        raise DecodeError(f"payload length {len(payload)} is not a multiple of 20")
    rec = np.frombuffer(payload, dtype=RECORD_DTYPE)
    base = pd.Timestamp(hour_start).tz_convert("UTC")
    ts = base + pd.to_timedelta(rec["ms"].astype("int64"), unit="ms")
    frame = pd.DataFrame(
        {
            "ts_utc": pd.DatetimeIndex(ts).astype("datetime64[ms, UTC]"),
            "bid": rec["bid"].astype("float64") / price_scale,
            "ask": rec["ask"].astype("float64") / price_scale,
            "bid_volume": rec["bv"].astype("float64"),
            "ask_volume": rec["av"].astype("float64"),
            "source": source,
        }
    )
    return frame[list(TICK_COLUMNS)]


def _empty() -> pd.DataFrame:
    frame = pd.DataFrame(
        {
            "ts_utc": pd.DatetimeIndex([], tz="UTC").astype("datetime64[ms, UTC]"),
            "bid": np.array([], dtype="float64"),
            "ask": np.array([], dtype="float64"),
            "bid_volume": np.array([], dtype="float64"),
            "ask_volume": np.array([], dtype="float64"),
            "source": pd.Series([], dtype="object"),
        }
    )
    return frame[list(TICK_COLUMNS)]
