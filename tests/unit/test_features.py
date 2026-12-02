import numpy as np
import pandas as pd
import pytest
from fixtures.synthetic import synthetic_closes

from xau.features.core import FeatureError, build_features, log_returns, realized_vol
from xau.targets import forward_variance


def test_log_return_and_realized_vol_hand_computed() -> None:
    close = synthetic_closes(30)
    r = log_returns(close)
    assert r.iloc[1] == pytest.approx(np.log(close.iloc[1] / close.iloc[0]))
    rv = realized_vol(r, 20)
    window = r.iloc[1:21]
    assert rv.iloc[20] == pytest.approx(np.sqrt(260 / 20 * (window**2).sum()))


def test_incomplete_windows_are_nan_never_backfilled() -> None:
    f = build_features(synthetic_closes(40))
    assert f["log_return"].iloc[:1].isna().all()
    assert f["realized_vol_20"].iloc[:20].isna().all()
    assert f["momentum_20"].iloc[:20].isna().all()
    assert f["realized_vol_20"].iloc[20:].notna().all()


def test_missing_session_must_be_explicit_and_never_zero() -> None:
    close = synthetic_closes(30)
    with pytest.raises(FeatureError):
        log_returns(close.drop(close.index[10]))  # silently missing weekday row
    gapped = close.copy()
    gapped.iloc[10] = np.nan  # explicit gap
    r = log_returns(gapped)
    assert r.iloc[10] != 0 and np.isnan(r.iloc[10]) and np.isnan(r.iloc[11])


def test_nonpositive_close_rejected() -> None:
    close = synthetic_closes(10)
    close.iloc[3] = -1.0
    with pytest.raises(FeatureError):
        log_returns(close)


def test_forward_variance_hand_computed() -> None:
    r = pd.Series([0.0, 0.1, 0.2, 0.3, 0.4, 0.5])
    v = forward_variance(r, 2)
    assert v.iloc[0] == pytest.approx((0.1**2 + 0.2**2) / 2)
    assert v.iloc[3] == pytest.approx((0.4**2 + 0.5**2) / 2)
    assert v.iloc[4:].isna().all()
