from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from xau.config import load_protocol
from xau.data.calendar import expected_sessions
from xau.evaluation.walk_forward import (
    Bands,
    WalkForwardError,
    plan_monthly_folds,
    training_event_threshold,
)

BANDS = load_protocol(Path(__file__).resolve().parents[2] / "configs" / "protocol.yaml").bands
# Weekday dates only (calendar arithmetic): no market data is involved.
SESSIONS = expected_sessions(date(2015, 9, 1), date(2023, 3, 31))


def test_bands_require_month_aligned_boundaries_and_13_month_embargo() -> None:
    with pytest.raises(WalkForwardError):
        Bands(date(2015, 12, 30), date(2021, 10, 31), date(2022, 12, 1))
    with pytest.raises(WalkForwardError, match="embargo"):
        Bands(date(2015, 12, 31), date(2021, 10, 31), date(2022, 11, 1))
    Bands(date(2015, 12, 31), date(2021, 10, 31), date(2022, 12, 1))


@pytest.mark.parametrize("h", [5, 20])
def test_no_training_label_crosses_fit_or_band_boundary(h: int) -> None:
    folds = plan_monthly_folds(SESSIONS, BANDS, h)
    assert folds
    for f in folds:
        cutoff = BANDS.label_cutoff(f.phase)
        assert f.fit_end_index == f.prediction_start - 1
        assert all(i + h <= f.fit_end_index for i in f.train_label_indices)
        if cutoff is not None:
            assert all(SESSIONS[i + h] <= cutoff for i in f.train_label_indices)
        # purged labels exist near the boundary: the last h origins are always excluded
        assert set(range(f.fit_end_index - h + 1, f.fit_end_index + 1)) <= set(
            f.excluded_label_indices
        )
        assert set(f.train_label_indices).isdisjoint(f.excluded_label_indices)


def test_final_and_validation_labels_sealed_and_embargo_has_no_folds() -> None:
    folds = plan_monthly_folds(SESSIONS, BANDS, 20)
    phases = {f.phase for f in folds}
    assert {"development", "validation", "final"} <= phases
    for f in folds:
        assert SESSIONS[f.prediction_start] > BANDS.development_end or f.phase == "development"
        if f.phase == "embargo":
            pytest.fail("embargo months must not produce folds")
        if f.phase == "validation":  # no validation-band label is trainable during validation
            assert all(SESSIONS[i + 20] <= BANDS.development_end for i in f.train_label_indices)
        if f.phase == "final":  # nothing from embargo or final is trainable
            assert all(SESSIONS[i + 20] <= BANDS.validation_end for i in f.train_label_indices)
    embargo_starts = [
        f for f in folds if BANDS.validation_end < SESSIONS[f.prediction_start] < BANDS.final_start
    ]
    assert embargo_starts == []


def test_plan_depends_only_on_dates_and_is_deterministic() -> None:
    a = plan_monthly_folds(SESSIONS, BANDS, 5)
    b = plan_monthly_folds(list(SESSIONS), BANDS, 5)
    assert a == b


def test_threshold_ignores_sealed_and_future_targets() -> None:
    folds = plan_monthly_folds(SESSIONS, BANDS, 20)
    fold = next(f for f in folds if f.phase == "validation")
    rng = np.random.default_rng(5)  # SYNTHETIC targets
    targets = pd.Series(rng.uniform(0.1, 0.4, len(SESSIONS)))
    base = training_event_threshold(targets, fold, 0.90)
    altered = targets.copy()
    altered.iloc[list(fold.excluded_label_indices)] = 99.0
    altered.iloc[fold.prediction_start :] = -99.0
    assert training_event_threshold(altered, fold, 0.90) == base


def test_first_month_and_short_history_handled() -> None:
    folds = plan_monthly_folds(SESSIONS, BANDS, 5)
    assert folds[0].fit_end_index >= 0
    with pytest.raises(WalkForwardError):
        plan_monthly_folds(list(reversed(SESSIONS[:10])), BANDS, 5)
