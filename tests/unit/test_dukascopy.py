from datetime import UTC, datetime

import pytest
from fixtures.synthetic import synthetic_bi5

from xau.data.dukascopy import DecodeError, decode_bi5, hour_relpath

H = datetime(2022, 3, 7, 14, tzinfo=UTC)
SRC = "synthetic:bi5"


def test_relpath_uses_zero_based_month() -> None:
    assert hour_relpath("XAUUSD", H) == "XAUUSD/2022/02/07/14h_ticks.bi5"


def test_decode_scales_and_orders_columns() -> None:
    raw = synthetic_bi5([(0, 1900500, 1900300, 1.5, 2.5), (1500, 1900600, 1900400, 1.0, 1.0)])
    t = decode_bi5(raw, H, 1000.0, SRC)
    assert list(t["bid"]) == [1900.3, 1900.4]
    assert list(t["ask"]) == [1900.5, 1900.6]
    assert list(t["ask_volume"]) == [1.5, 1.0] and list(t["bid_volume"]) == [2.5, 1.0]
    assert t["ts_utc"].iloc[1] - t["ts_utc"].iloc[0] == __import__("pandas").Timedelta(1500, "ms")
    assert str(t["ts_utc"].dt.tz) == "UTC" and set(t["source"]) == {SRC}


def test_empty_file_is_zero_ticks() -> None:
    assert len(decode_bi5(b"", H, 1000.0, SRC)) == 0


def test_corrupt_and_misaligned_payloads_rejected() -> None:
    with pytest.raises(DecodeError):
        decode_bi5(b"not lzma", H, 1000.0, SRC)
    import lzma

    with pytest.raises(DecodeError, match="multiple of 20"):
        decode_bi5(lzma.compress(b"x" * 21), H, 1000.0, SRC)


def test_naive_hour_and_bad_scale_rejected() -> None:
    with pytest.raises(DecodeError):
        decode_bi5(b"", datetime(2022, 1, 1), 1000.0, SRC)
    with pytest.raises(DecodeError):
        decode_bi5(b"", H, 0.0, SRC)
