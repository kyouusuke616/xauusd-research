from pathlib import Path

import numpy as np
import pytest

from xau.evaluation.causality import assert_causal
from xau.experiments.registry import AttemptRegistry, RegistryError
from xau.models import base


def causal_toy_probs(x: np.ndarray) -> np.ndarray:
    """SYNTHETIC toy filter: logistic of an exponential running mean (row t uses obs 0..t)."""
    state = 0.0
    out = np.empty((x.size, 2))
    for t, v in enumerate(x):
        state = 0.9 * state + 0.1 * abs(v)
        p = 1 / (1 + np.exp(-state))
        out[t] = (1 - p, p)
    return out


def smoothed_toy_probs(x: np.ndarray) -> np.ndarray:
    """SYNTHETIC deliberately non-causal 'smoother': uses the full-sample mean."""
    p = 1 / (1 + np.exp(-np.abs(x) - np.mean(np.abs(x))))
    return np.column_stack([1 - p, p])


def test_regime_interface_exposes_filtering_only() -> None:
    methods = {m for m in dir(base.FilteredRegimeModel) if not m.startswith("_")}
    assert "filtered_probabilities" in methods
    assert not any("smooth" in m for m in methods)


def test_causal_filter_passes_and_smoother_is_caught() -> None:
    data = np.random.default_rng(1).normal(size=200)
    bump = lambda x: x + 5.0  # noqa: E731
    assert_causal(causal_toy_probs, data, cut=100, perturb=bump)
    with pytest.raises(AssertionError):
        assert_causal(smoothed_toy_probs, data, cut=100, perturb=bump)


def test_attempts_are_exclusive_budgeted_and_selection_only(tmp_path: Path) -> None:
    reg = AttemptRegistry(tmp_path, budget=2)
    reg.register_attempt("a1", "development", {"model": "ewma"})
    with pytest.raises(RegistryError, match="immutable"):
        reg.register_attempt("a1", "development", {"model": "other"})
    reg.register_attempt("a2", "validation", {"model": "garch"})
    with pytest.raises(RegistryError, match="budget"):
        reg.register_attempt("a3", "validation", {})
    with pytest.raises(RegistryError, match="only in development or validation"):
        AttemptRegistry(tmp_path / "x").register_attempt("f1", "final", {})


def test_final_band_opens_once_and_closes_selection(tmp_path: Path) -> None:
    reg = AttemptRegistry(tmp_path)
    reg.require_final_sealed()
    with pytest.raises(RegistryError, match="missing bindings"):
        reg.open_final({"config_sha256": "x"})
    binding = {
        "config_sha256": "a",
        "code_commit": "b",
        "source_manifest_sha256": "c",
        "attempt_log_sha256": "d",
    }
    reg.open_final(binding)
    with pytest.raises(RegistryError, match="immutable"):
        reg.open_final(binding)
    with pytest.raises(RegistryError, match="already opened"):
        reg.require_final_sealed()
