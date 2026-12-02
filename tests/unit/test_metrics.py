import numpy as np
import pytest

from xau.evaluation.metrics import brier, paired_block_bootstrap_ci, qlike, wilson_interval


def test_qlike_hand_computed() -> None:
    out = qlike(np.array([4.0]), np.array([2.0]))
    assert out[0] == pytest.approx(np.log(2.0) + 2.0)


def test_qlike_minimised_at_truth_and_requires_positive_forecast() -> None:
    v = np.array([1.0])
    assert qlike(v, np.array([1.0]))[0] < qlike(v, np.array([2.0]))[0]
    assert qlike(v, np.array([0.5]))[0] > qlike(v, np.array([1.0]))[0]
    with pytest.raises(ValueError):
        qlike(v, np.array([0.0]))
    assert np.isfinite(qlike(np.array([0.0]), np.array([1.0]))[0])  # zero realized is fine


def test_brier_hand_computed_and_validation() -> None:
    assert brier(np.array([0.8, 0.2]), np.array([1.0, 0.0])).tolist() == pytest.approx([0.04, 0.04])
    with pytest.raises(ValueError):
        brier(np.array([1.2]), np.array([1.0]))


def test_bootstrap_enforces_min_block_and_is_deterministic() -> None:
    a = np.linspace(0, 1, 200)
    b = a + 0.1
    with pytest.raises(ValueError):
        paired_block_bootstrap_ci(a, b, block=10, seed=1)
    r1 = paired_block_bootstrap_ci(a, b, repetitions=500, seed=3)
    r2 = paired_block_bootstrap_ci(a, b, repetitions=500, seed=3)
    assert r1 == r2
    assert r1[0] == pytest.approx(-0.1)
    assert r1[1][0] <= r1[0] <= r1[1][1]


def test_wilson_known_values_and_overlap_widens() -> None:
    lo, hi = wilson_interval(5, 10)
    assert lo == pytest.approx(0.2366, abs=1e-3) and hi == pytest.approx(0.7634, abs=1e-3)
    w1 = wilson_interval(50, 100)
    w2 = wilson_interval(50, 100, overlap=5)
    assert (w2[1] - w2[0]) > (w1[1] - w1[0])
