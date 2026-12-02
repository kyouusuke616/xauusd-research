"""Primary scores (QLIKE, Brier), paired moving-block bootstrap and Wilson intervals."""

from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]
MIN_BLOCK = 20


def qlike(realized_var: FloatArray, predicted_var: FloatArray) -> FloatArray:
    """Per-origin QLIKE ``log(vhat) + V / vhat``; predicted variance must be strictly positive."""
    v = np.asarray(realized_var, dtype="float64")
    p = np.asarray(predicted_var, dtype="float64")
    if v.shape != p.shape or (p <= 0).any() or not np.isfinite(p).all() or (v < 0).any():
        raise ValueError("invalid variances for QLIKE")
    return np.asarray(np.log(p) + v / p, dtype="float64")


def brier(prob: FloatArray, outcome: FloatArray) -> FloatArray:
    """Per-origin Brier loss ``(p - Y)^2``."""
    p = np.asarray(prob, dtype="float64")
    y = np.asarray(outcome, dtype="float64")
    if p.shape != y.shape or ((p < 0) | (p > 1)).any() or not np.isin(y, (0.0, 1.0)).all():
        raise ValueError("invalid probabilities or outcomes for Brier")
    return np.asarray((p - y) ** 2, dtype="float64")


def paired_block_bootstrap_ci(
    loss_a: FloatArray,
    loss_b: FloatArray,
    *,
    block: int = MIN_BLOCK,
    repetitions: int = 10_000,
    seed: int,
    confidence: float = 0.95,
) -> tuple[float, tuple[float, float]]:
    """Mean paired loss difference ``a - b`` (negative favours a) with a moving-block CI.

    Origins must be in chronological order and identical for both models.
    """
    if block < MIN_BLOCK:
        raise ValueError(f"block length must be >= {MIN_BLOCK}")
    d = np.asarray(loss_a, dtype="float64") - np.asarray(loss_b, dtype="float64")
    n = d.size
    if n < block:
        raise ValueError("fewer origins than the block length")
    rng = np.random.default_rng(seed)
    n_blocks = -(-n // block)
    starts = rng.integers(0, n - block + 1, size=(repetitions, n_blocks))
    idx = (starts[:, :, None] + np.arange(block)).reshape(repetitions, -1)[:, :n]
    means = d[idx].mean(axis=1)
    lo, hi = np.quantile(means, [(1 - confidence) / 2, 1 - (1 - confidence) / 2])
    return float(d.mean()), (float(lo), float(hi))


def wilson_interval(k: int, n: int, level: float = 0.95, overlap: int = 1) -> tuple[float, float]:
    """Wilson interval; ``overlap`` shrinks n to ``n / overlap`` for overlapping windows."""
    if not 0 <= k <= n or n < 1 or overlap < 1:
        raise ValueError("invalid counts")
    n_eff = max(1, round(n / overlap))
    k_eff = round(k * n_eff / n)
    z = NormalDist().inv_cdf(1 - (1 - level) / 2)
    p = k_eff / n_eff
    denom = 1 + z**2 / n_eff
    centre = (p + z**2 / (2 * n_eff)) / denom
    half = z * math.sqrt(p * (1 - p) / n_eff + z**2 / (4 * n_eff**2)) / denom
    return centre - half, centre + half
