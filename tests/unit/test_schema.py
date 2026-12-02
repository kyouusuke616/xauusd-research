from datetime import date

import numpy as np
import pandas as pd
import pytest
from fixtures.synthetic import synthetic_ticks

from xau.data.calendar import expected_sessions
from xau.data.schema import DataValidationError, ensure_valid, validate_ticks


def good() -> pd.DataFrame:
    return synthetic_ticks(expected_sessions(date(2024, 1, 8), date(2024, 1, 12)))


def test_valid_synthetic_ticks_pass() -> None:
    assert validate_ticks(good()).ok


def test_negative_spread_is_error() -> None:
    t = good()
    t.loc[3, "ask"] = t.loc[3, "bid"] - 1.0
    assert any("negative spread" in e for e in validate_ticks(t).errors)


def test_zero_spread_is_warning_only() -> None:
    t = good()
    t.loc[3, "ask"] = t.loc[3, "bid"]
    report = validate_ticks(t)
    assert report.ok and report.warnings


def test_duplicate_timestamps_rejected_not_deduplicated() -> None:
    t = good()
    t.loc[4, "ts_utc"] = t.loc[3, "ts_utc"]
    assert any("duplicate" in e for e in validate_ticks(t).errors)
    assert len(t) == len(good())


def test_unsorted_nonfinite_and_nonpositive_rejected() -> None:
    t = good().iloc[::-1].reset_index(drop=True)
    assert any("sorted" in e for e in validate_ticks(t).errors)
    t = good()
    t.loc[0, "bid"] = np.nan
    assert not validate_ticks(t).ok
    t = good()
    t.loc[0, "bid"] = -1.0
    assert not validate_ticks(t).ok


def test_naive_or_wrong_columns_rejected() -> None:
    t = good()
    t["ts_utc"] = t["ts_utc"].dt.tz_localize(None)
    with pytest.raises(DataValidationError):
        ensure_valid(t)
    with pytest.raises(DataValidationError):
        ensure_valid(good().drop(columns=["source"]))
