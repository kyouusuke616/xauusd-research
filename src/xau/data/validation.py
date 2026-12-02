"""Session-level data-contract validation (docs/data_contract.md, rules 4-8).

Streams monthly tick tables in chronological order and emits one summary row per session; tick
tables are never modified, nothing is filled. Thresholds here are *reporting* parameters: the
frozen values are chosen from the coverage report in Phase 1 and written to the protocol config.
No returns or performance are computed anywhere in this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from xau.data.calendar import assign_sessions, in_weekend_closure, session_close_utc
from xau.data.schema import validate_ticks

SPREAD_BIN = 0.01  # USD per troy ounce
N_SPREAD_BINS = 1001  # last bin is overflow (>= 10.00)


@dataclass(frozen=True)
class Thresholds:
    """Reporting thresholds (NOT frozen protocol values)."""

    max_tick_gap_minutes: float = 60.0
    max_close_staleness_minutes: float = 30.0
    min_ticks_per_session: int = 100
    jump_spread_multiple: float = 50.0


@dataclass
class SpreadHistogram:
    """Mergeable spread histogram, overall and by UTC hour (exact to ``SPREAD_BIN``)."""

    overall: np.ndarray = field(default_factory=lambda: np.zeros(N_SPREAD_BINS, dtype="int64"))
    by_hour: np.ndarray = field(
        default_factory=lambda: np.zeros((24, N_SPREAD_BINS), dtype="int64")
    )

    def add(self, spread: np.ndarray, hours: np.ndarray) -> None:
        bins = np.clip(np.floor(spread / SPREAD_BIN).astype("int64"), 0, N_SPREAD_BINS - 1)
        self.overall += np.bincount(bins, minlength=N_SPREAD_BINS)
        flat = np.bincount(hours * N_SPREAD_BINS + bins, minlength=24 * N_SPREAD_BINS)
        self.by_hour += flat.reshape(24, N_SPREAD_BINS)


def hist_quantile(counts: np.ndarray, q: float) -> float:
    """Upper-edge quantile of a spread histogram (NaN when empty)."""
    total = int(counts.sum())
    if total == 0:
        return float("nan")
    idx = int(np.searchsorted(np.cumsum(counts), q * total, side="left"))
    return (idx + 1) * SPREAD_BIN


@dataclass(frozen=True)
class SessionSummary:
    session: pd.Timestamp  # session date (naive, New York calendar)
    n_ticks: int
    first_ts: pd.Timestamp
    last_ts: pd.Timestamp
    close_staleness_min: float
    max_gap_min: float
    n_gaps_over: int
    weekend_ticks: int
    zero_spread: int
    negative_spread: int
    jumps: int


def summarize_session(
    session: pd.Timestamp, frame: pd.DataFrame, th: Thresholds, hist: SpreadHistogram | None
) -> SessionSummary:
    ts = pd.DatetimeIndex(frame["ts_utc"])
    bid = frame["bid"].to_numpy()
    ask = frame["ask"].to_numpy()
    spread = ask - bid
    return _summary(session, ts, bid, ask, spread, th, hist)


def _summary(
    session: pd.Timestamp,
    ts: pd.DatetimeIndex,
    bid: np.ndarray,
    ask: np.ndarray,
    spread: np.ndarray,
    th: Thresholds,
    hist: SpreadHistogram | None,
) -> SessionSummary:
    gaps = (
        np.asarray(np.diff(ts.tz_convert("UTC").tz_localize(None)) / pd.Timedelta(minutes=1))
        if len(ts) > 1
        else np.zeros(0)
    )
    close = pd.Timestamp(session_close_utc(session.date()))
    mid = (bid + ask) / 2.0
    local_spread = np.maximum(spread[1:], spread[:-1])
    jumps = (
        int(
            (
                np.abs(np.diff(mid))
                > th.jump_spread_multiple * np.maximum(local_spread, SPREAD_BIN)
            ).sum()
        )
        if len(mid) > 1
        else 0
    )
    if hist is not None:
        hist.add(spread[spread >= 0], np.asarray(ts.hour)[spread >= 0])
    return SessionSummary(
        session=session,
        n_ticks=len(ts),
        first_ts=ts[0],
        last_ts=ts[-1],
        close_staleness_min=float((close - ts[-1]) / pd.Timedelta(minutes=1)),
        max_gap_min=float(gaps.max()) if len(gaps) else 0.0,
        n_gaps_over=int((gaps > th.max_tick_gap_minutes).sum()),
        weekend_ticks=int(in_weekend_closure(ts).sum()),
        zero_spread=int((spread == 0).sum()),
        negative_spread=int((spread < 0).sum()),
        jumps=jumps,
    )


@dataclass
class MonthIssues:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class SessionStream:
    """Feed monthly tick tables in order; sessions straddling a month edge are joined, not split."""

    def __init__(self, th: Thresholds) -> None:
        self.th = th
        self.sessions: list[SessionSummary] = []
        self.issues: dict[str, MonthIssues] = {}
        self.spreads: dict[int, SpreadHistogram] = {}  # keyed by session year
        self._carry: pd.DataFrame | None = None
        self._last_ts: pd.Timestamp | None = None

    def feed(self, month: str, ticks: pd.DataFrame) -> None:
        report = validate_ticks(ticks)
        self.issues[month] = MonthIssues(list(report.errors), list(report.warnings))
        if not report.ok and any("columns" in e or "timezone" in e for e in report.errors):
            return
        if len(ticks) == 0:
            return
        if self._last_ts is not None and ticks["ts_utc"].iloc[0] <= self._last_ts:
            self.issues[month].errors.append("timestamps overlap or precede the previous month")
        self._last_ts = ticks["ts_utc"].iloc[-1]
        frame = ticks if self._carry is None else pd.concat([self._carry, ticks], ignore_index=True)
        sess = assign_sessions(pd.DatetimeIndex(frame["ts_utc"]))
        last = sess.max()
        mask = np.asarray(sess == last)
        self._carry = frame[mask].reset_index(drop=True)
        self._emit(frame[~mask], sess[~mask])

    def finish(self) -> None:
        """Flush the final (possibly partial) session; the caller reports its boundary status."""
        if self._carry is not None and len(self._carry):
            sess = assign_sessions(pd.DatetimeIndex(self._carry["ts_utc"]))
            self._emit(self._carry, sess)
            self._carry = None

    def _emit(self, frame: pd.DataFrame, sess: pd.DatetimeIndex) -> None:
        if not len(frame):
            return
        days = np.asarray(sess)
        for day in np.unique(days):
            part = frame[days == day]
            stamp = pd.Timestamp(day)
            hist = self.spreads.setdefault(stamp.year, SpreadHistogram())
            self.sessions.append(summarize_session(stamp, part, self.th, hist))
