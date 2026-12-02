"""Monthly expanding walk-forward planner with maturity purge and band sealing.

The planner receives session *dates only*; it can never read target values. Label ``i`` for
horizon ``h`` matures at index ``i + h``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd


class WalkForwardError(ValueError):
    """A temporal boundary or session table is invalid."""


def _add_months(d: date, months: int) -> date:
    total = d.year * 12 + (d.month - 1) + months
    return date(total // 12, total % 12 + 1, d.day)


@dataclass(frozen=True)
class Bands:
    development_end: date
    validation_end: date
    final_start: date
    embargo_months: int = 13

    def __post_init__(self) -> None:
        if (self.development_end + timedelta(days=1)).day != 1:
            raise WalkForwardError("development_end must be a month end")
        if (self.validation_end + timedelta(days=1)).day != 1:
            raise WalkForwardError("validation_end must be a month end")
        if self.final_start.day != 1:
            raise WalkForwardError("final_start must be a month start")
        if self.development_end >= self.validation_end:
            raise WalkForwardError("development must end before validation ends")
        earliest = _add_months(self.validation_end + timedelta(days=1), self.embargo_months)
        if self.final_start < earliest:
            raise WalkForwardError(f"embargo too short: final_start must be >= {earliest}")

    def phase_of(self, d: date) -> str:
        if d <= self.development_end:
            return "development"
        if d <= self.validation_end:
            return "validation"
        if d < self.final_start:
            return "embargo"
        return "final"

    def label_cutoff(self, phase: str) -> date | None:
        """Latest label-maturity date a fold of ``phase`` may train on (None = unrestricted)."""
        return {"development": None, "validation": self.development_end}.get(
            phase, self.validation_end
        )


@dataclass(frozen=True)
class Fold:
    phase: str
    horizon: int
    fit_end_index: int
    prediction_start: int
    prediction_stop: int
    train_label_indices: tuple[int, ...]
    excluded_label_indices: tuple[int, ...]


def plan_monthly_folds(sessions: Sequence[date], bands: Bands, horizon: int) -> list[Fold]:
    """One fold per calendar month: refit before the first session, predict that month.

    Embargo months produce no folds. Training labels need maturity index <= fit end (purges labels
    crossing the fit boundary) and, for validation/final folds, maturity date <= the previous
    band's end (labels of the fold's own band stay sealed).
    """
    if horizon < 1:
        raise WalkForwardError("horizon must be positive")
    dates = list(sessions)
    if any(b <= a for a, b in zip(dates, dates[1:], strict=False)):
        raise WalkForwardError("sessions must be strictly increasing")
    month_starts = [
        i for i, d in enumerate(dates) if i == 0 or (d.year, d.month) != _ym(dates[i - 1])
    ]
    folds: list[Fold] = []
    for k, start in enumerate(month_starts):
        stop = month_starts[k + 1] if k + 1 < len(month_starts) else len(dates)
        phase = bands.phase_of(dates[start])
        if start == 0 or phase == "embargo":
            continue
        fit_end = start - 1
        cutoff = bands.label_cutoff(phase)
        train: list[int] = []
        excluded: list[int] = []
        for i in range(fit_end + 1):
            mature = i + horizon
            ok = mature <= fit_end and (cutoff is None or dates[mature] <= cutoff)
            (train if ok else excluded).append(i)
        folds.append(Fold(phase, horizon, fit_end, start, stop, tuple(train), tuple(excluded)))
    return folds


def _ym(d: date) -> tuple[int, int]:
    return (d.year, d.month)


def training_event_threshold(targets: pd.Series, fold: Fold, quantile: float) -> float:
    """Event threshold from eligible (matured, in-band) training targets only."""
    values = targets.to_numpy(dtype="float64")[list(fold.train_label_indices)]
    if values.size == 0 or not np.isfinite(values).all():
        raise WalkForwardError("training targets are empty or non-finite")
    return float(np.quantile(values, quantile))
