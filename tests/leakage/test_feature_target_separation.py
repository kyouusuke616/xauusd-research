import ast
from pathlib import Path

import numpy as np
import pytest
from fixtures.synthetic import synthetic_closes

from xau.evaluation.causality import assert_causal
from xau.features.core import build_features

SRC = Path(__file__).resolve().parents[2] / "src" / "xau"


def imported_modules(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names |= {f"{node.module}.{a.name}" for a in node.names}
    return names


def test_features_never_import_targets() -> None:
    for path in (SRC / "features").glob("*.py"):
        assert not any(m.endswith("targets") for m in imported_modules(path)), path


def test_feature_columns_contain_no_forward_quantities() -> None:
    cols = build_features(synthetic_closes(60)).columns
    assert not any("forward" in c or "target" in c for c in cols)


def test_features_are_causal_under_future_perturbation() -> None:
    closes = synthetic_closes(120)
    index = closes.index

    def feature_matrix(values: np.ndarray) -> np.ndarray:
        import pandas as pd

        return build_features(pd.Series(values, index=index)).to_numpy()

    assert_causal(feature_matrix, closes.to_numpy(), cut=80, perturb=lambda x: x * 1.5 + 3.0)


def test_checker_detects_a_lookahead_function() -> None:
    data = np.arange(50.0)

    def centered_mean(x: np.ndarray) -> np.ndarray:  # deliberately non-causal
        out = x.copy()
        out[:-1] = (x[:-1] + x[1:]) / 2
        return out

    with pytest.raises(AssertionError, match="look-ahead"):
        assert_causal(centered_mean, data, cut=25, perturb=lambda x: x + 100.0)
