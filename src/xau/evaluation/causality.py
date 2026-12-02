"""Reusable look-ahead checks: row ``t`` of an output must not depend on inputs after ``t``."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]


def assert_causal(
    func: Callable[[FloatArray], FloatArray],
    data: FloatArray,
    *,
    cut: int,
    perturb: Callable[[FloatArray], FloatArray],
) -> None:
    """Raise AssertionError if outputs before ``cut`` change when inputs from ``cut`` on change.

    Works for feature functions and for filtered regime probabilities (row t uses obs 0..t).
    """
    base = np.asarray(func(data.copy()), dtype="float64")
    altered = data.copy()
    altered[cut:] = perturb(altered[cut:])
    other = np.asarray(func(altered), dtype="float64")
    if not np.array_equal(base[:cut], other[:cut], equal_nan=True):
        raise AssertionError(f"output before index {cut} depends on later inputs (look-ahead)")
