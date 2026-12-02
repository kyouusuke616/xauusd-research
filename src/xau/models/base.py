"""Interfaces for volatility and regime models.

``FilteredRegimeModel`` deliberately exposes only ``filtered_probabilities``: row ``t`` must use
observations ``0..t`` only. There is no smoothing method; smoothed posteriors are not allowed.
"""

from __future__ import annotations

from typing import Protocol

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]


class VarianceForecaster(Protocol):
    """Fits on training returns only; forecasts mean daily variance over the next h sessions."""

    def fit(self, train_returns: FloatArray) -> None: ...

    def forecast_variance(self, returns_to_t: FloatArray, horizon: int) -> float: ...


class FilteredRegimeModel(Protocol):
    n_states: int

    def fit(self, train_observations: FloatArray) -> None: ...

    def filtered_probabilities(self, observations: FloatArray) -> FloatArray:
        """Return an (n, n_states) array whose row t is P(S_t | y_0..y_t)."""
        ...
