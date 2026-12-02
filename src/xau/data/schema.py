"""Tick schema and validation (docs/data_contract.md)."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

TICK_COLUMNS = ("ts_utc", "bid", "ask", "bid_volume", "ask_volume", "source")


class DataValidationError(ValueError):
    """Tick data violates the data contract."""


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def validate_ticks(ticks: pd.DataFrame) -> ValidationReport:
    """Validate a tick table without modifying it; never deduplicates or repairs."""
    report = ValidationReport()
    if tuple(ticks.columns) != TICK_COLUMNS:
        report.errors.append(f"columns must be exactly {TICK_COLUMNS}")
        return report
    ts = ticks["ts_utc"]
    if not isinstance(ts.dtype, pd.DatetimeTZDtype) or str(ts.dt.tz) != "UTC":
        report.errors.append("ts_utc must be timezone-aware UTC")
        return report
    if ticks.empty:
        report.errors.append("no ticks")
        return report
    for col in ("bid", "ask", "bid_volume", "ask_volume"):
        if ticks[col].dtype != np.float64:
            report.errors.append(f"{col} must be float64")
            return report
        if not np.isfinite(ticks[col].to_numpy()).all():
            report.errors.append(f"{col} has non-finite values")
    if (ticks["bid"] <= 0).any() or (ticks["ask"] <= 0).any():
        report.errors.append("bid and ask must be positive")
    if (ticks["bid_volume"] < 0).any() or (ticks["ask_volume"] < 0).any():
        report.errors.append("volumes must be non-negative")
    spread = ticks["ask"] - ticks["bid"]
    if (spread < 0).any():
        report.errors.append(f"negative spread in {int((spread < 0).sum())} ticks")
    if (spread == 0).any():
        report.warnings.append(f"zero spread in {int((spread == 0).sum())} ticks")
    if ts.duplicated().any():
        # Contract: identical duplicate rows are counted and reported, conflicting ones are errors.
        ident = int(ticks.duplicated().sum())
        conflicting = int(ts.duplicated().sum()) - ident
        if ident:
            report.warnings.append(f"identical duplicate rows: {ident}")
        if conflicting:
            report.errors.append(f"duplicate timestamps with conflicting quotes: {conflicting}")
    if not ts.is_monotonic_increasing:
        report.errors.append("timestamps are not sorted ascending")
    return report


def ensure_valid(ticks: pd.DataFrame) -> None:
    report = validate_ticks(ticks)
    if not report.ok:
        raise DataValidationError("; ".join(report.errors))
