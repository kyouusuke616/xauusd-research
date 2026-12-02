"""Forward-looking targets. Deliberately separate from features; never imported by them."""

from __future__ import annotations

import numpy as np
import pandas as pd

from xau.data.calendar import SESSIONS_PER_YEAR


def forward_variance(returns: pd.Series, horizon: int) -> pd.Series:
    """V_{t,h} = mean of r_{t+1..t+h}^2; NaN unless the full forward window exists."""
    if horizon < 1:
        raise ValueError("horizon must be positive")
    sq = returns**2
    fwd = sq.iloc[::-1].rolling(horizon, min_periods=horizon).mean().iloc[::-1].shift(-1)
    return pd.Series(fwd, name=f"forward_variance_{horizon}")


def forward_vol(returns: pd.Series, horizon: int) -> pd.Series:
    var = forward_variance(returns, horizon)
    return pd.Series(np.sqrt(SESSIONS_PER_YEAR * var), name=f"forward_vol_{horizon}")
