"""Causal features. This module must never import target code (enforced by a leakage test)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from xau.data.calendar import SESSIONS_PER_YEAR


class FeatureError(ValueError):
    """Input series violates the feature contract."""


def assert_consecutive_sessions(index: pd.Index) -> None:
    """Index must be strictly increasing consecutive weekdays; gaps must be explicit NaN rows."""
    dates = pd.DatetimeIndex(index)
    if len(dates) < 2:
        return
    if (np.asarray(dates.weekday) >= 5).any():
        raise FeatureError("weekend session dates are not allowed")
    gaps = np.diff(dates.values).astype("timedelta64[D]").astype(int)
    expected = np.where(np.asarray(dates.weekday)[:-1] == 4, 3, 1)
    if not (gaps == expected).all():
        raise FeatureError("sessions must be unique, sorted and consecutive weekdays")


def log_returns(close: pd.Series) -> pd.Series:
    """r_t = ln(P_t / P_{t-1}); missing if either close is missing; never zero-filled."""
    assert_consecutive_sessions(close.index)
    values = close.to_numpy(dtype="float64")
    if (values[~np.isnan(values)] <= 0).any() or np.isinf(values).any():
        raise FeatureError("closes must be finite and positive")
    return pd.Series(np.log(close).diff(), name="log_return")


def realized_vol(
    returns: pd.Series, window: int = 20, sessions_per_year: int = SESSIONS_PER_YEAR
) -> pd.Series:
    """Annualized uncentered realized volatility over a complete window (NaN otherwise)."""
    ssq = (returns**2).rolling(window, min_periods=window).sum()
    return pd.Series(np.sqrt(sessions_per_year / window * ssq), name=f"realized_vol_{window}")


def momentum(close: pd.Series, window: int = 20) -> pd.Series:
    """ln(P_t / P_{t-window}) with both endpoints required."""
    assert_consecutive_sessions(close.index)
    return pd.Series(np.log(close).diff(window), name=f"momentum_{window}")


def build_features(close: pd.Series) -> pd.DataFrame:
    returns = log_returns(close)
    return pd.concat([returns, realized_vol(returns), momentum(close)], axis=1)


def realized_variance_5min(ticks: pd.DataFrame) -> pd.Series:
    """Session realized variance from fixed 5-minute mid returns (HAR-RV input). Phase 1+."""
    raise NotImplementedError("implemented after the real-data acceptance gate")
