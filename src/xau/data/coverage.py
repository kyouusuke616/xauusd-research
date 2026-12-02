"""Coverage report from validated ticks. Descriptive only: no returns, no performance.

Reads monthly Parquet files strictly inside development+validation (``guard``); the embargo and
the final band are never opened. The development start is *proposed* from coverage alone by a rule
declared in this file, then recorded by hand in the protocol config with its justification.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from xau.data.calendar import expected_sessions
from xau.data.guard import month_key_to_start, readable_in_phase1
from xau.data.validation import SessionStream, Thresholds, hist_quantile
from xau.evaluation.walk_forward import Bands

# Provisional coverage rule for the development start (declared before looking at any data):
# a month is "complete" when >= MIN_VALID_FRACTION of its expected weekday sessions are valid and
# it has no tick-level errors. The start is the first month from which every later readable month
# is complete.
MIN_VALID_FRACTION = 0.95
QUANTILES = (0.05, 0.25, 0.5, 0.75, 0.95, 0.99)


@dataclass(frozen=True)
class Coverage:
    sessions: pd.DataFrame  # one row per expected weekday session, with a `valid` flag
    monthly: pd.DataFrame
    stream: SessionStream
    skipped_sealed: list[str]
    thresholds: Thresholds


def load_months(data_dir: Path, bands: Bands) -> tuple[list[str], list[str]]:
    """Month keys available on disk, split into (readable in Phase 1, sealed and untouched)."""
    keys = sorted(p.stem for p in (data_dir / "processed" / "ticks").glob("*.parquet"))
    readable = [k for k in keys if readable_in_phase1(k, bands)]
    return readable, [k for k in keys if k not in readable]


def build_coverage(data_dir: Path, bands: Bands, th: Thresholds) -> Coverage:
    months, sealed = load_months(data_dir, bands)
    if not months:
        raise FileNotFoundError("no readable monthly Parquet files; run ingestion first")
    stream = SessionStream(th)
    for month in months:
        stream.feed(month, pd.read_parquet(data_dir / "processed" / "ticks" / f"{month}.parquet"))
    stream.finish()
    return summarize(stream, months, sealed, th)


def summarize(
    stream: SessionStream, months: list[str], sealed: list[str], th: Thresholds
) -> Coverage:
    got = pd.DataFrame([s.__dict__ for s in stream.sessions])
    if got.empty:
        raise ValueError("no sessions with ticks")
    got = got.set_index("session")
    first, last = got.index.min().date(), got.index.max().date()
    expected = pd.DatetimeIndex(expected_sessions(first, last))
    table = got.reindex(expected)
    table["present"] = table["n_ticks"].notna()
    table["n_ticks"] = table["n_ticks"].fillna(0).astype("int64")
    ok = (
        table["present"]
        & (table["n_ticks"] >= th.min_ticks_per_session)
        & (table["close_staleness_min"] <= th.max_close_staleness_minutes)
        & (table["negative_spread"].fillna(0) == 0)
    )
    table["valid"] = ok
    idx = pd.DatetimeIndex(table.index)
    table["month"] = idx.strftime("%Y-%m")
    monthly = table.groupby("month").agg(
        expected=("present", "size"),
        present=("present", "sum"),
        valid=("valid", "sum"),
        ticks=("n_ticks", "sum"),
        gap_sessions=("n_gaps_over", lambda s: int((s.fillna(0) > 0).sum())),
        weekend_ticks=("weekend_ticks", lambda s: int(s.fillna(0).sum())),
        jumps=("jumps", lambda s: int(s.fillna(0).sum())),
    )
    monthly["valid_fraction"] = monthly["valid"] / monthly["expected"]
    monthly["tick_errors"] = [
        len(stream.issues[m].errors) if m in stream.issues else 0 for m in monthly.index
    ]
    return Coverage(table, monthly, stream, sealed, th)


def propose_development_start(monthly: pd.DataFrame) -> str | None:
    """First month from which every later month meets the coverage rule (None if none does)."""
    complete = (monthly["valid_fraction"] >= MIN_VALID_FRACTION) & (monthly["tick_errors"] == 0)
    start: str | None = None
    for month, flag in complete.items():
        if flag:
            start = start or str(month)
        else:
            start = None
    return start


def _spread_rows(cov: Coverage) -> list[str]:
    rows = []
    for year in sorted(cov.stream.spreads):
        h = cov.stream.spreads[year].overall
        qs = " | ".join(f"{hist_quantile(h, q):.2f}" for q in QUANTILES)
        rows.append(f"| {year} | {int(h.sum())} | {qs} |")
    return rows


def _hour_rows(cov: Coverage) -> list[str]:
    total = np.zeros_like(next(iter(cov.stream.spreads.values())).by_hour)
    for h in cov.stream.spreads.values():
        total += h.by_hour
    return [
        f"| {hr:02d} | {int(total[hr].sum())} | {hist_quantile(total[hr], 0.5):.2f} "
        f"| {hist_quantile(total[hr], 0.95):.2f} |"
        for hr in range(24)
    ]


def render_markdown(cov: Coverage, bands: Bands, snapshot_note: str) -> str:
    t = cov.sessions
    th = cov.thresholds
    m = cov.monthly
    proposal = propose_development_start(m)
    n_stale = int(
        (t["present"] & (t["close_staleness_min"] > th.max_close_staleness_minutes)).sum()
    )
    n_low = int((t["present"] & (t["n_ticks"] < th.min_ticks_per_session)).sum())
    yearly = t.groupby(pd.DatetimeIndex(t.index).year).agg(
        expected=("present", "size"), present=("present", "sum"), valid=("valid", "sum")
    )
    lines = [
        "# XAU-001 coverage report (Phase 1)",
        "",
        f"Snapshot: {snapshot_note}",
        f"Readable window: through {bands.validation_end} (development + validation only). "
        f"Sealed months not opened: {', '.join(cov.skipped_sealed) or 'none present'}.",
        "",
        "This report is descriptive. It contains no returns and no performance. Thresholds below "
        "are *reporting* thresholds, not frozen protocol values.",
        "",
        f"Reporting thresholds: max_tick_gap_minutes={th.max_tick_gap_minutes}, "
        f"max_close_staleness_minutes={th.max_close_staleness_minutes}, "
        f"min_ticks_per_session={th.min_ticks_per_session}, "
        f"jump_spread_multiple={th.jump_spread_multiple}. "
        f"A session is *valid* if present, >= min ticks, close not stale, no negative spread.",
        "",
        "## Overall",
        "",
        f"- Expected weekday sessions: {len(t)}; present: {int(t['present'].sum())}; "
        f"valid: {int(t['valid'].sum())} ({100 * t['valid'].mean():.2f}% valid bars)",
        f"- First/last session with ticks: {t.index[t['present']].min().date()} / "
        f"{t.index[t['present']].max().date()} (the first and last sessions may be partial)",
        f"- Sessions with intra-session gaps over threshold: {int((t['n_gaps_over'] > 0).sum())}",
        f"- Stale closes: {n_stale}; low-tick sessions: {n_low}",
        f"- Ticks inside the weekend closure: {int(t['weekend_ticks'].fillna(0).sum())} (warning)",
        f"- Price jumps over {th.jump_spread_multiple}x local spread: "
        f"{int(t['jumps'].fillna(0).sum())} (flagged, prices untouched)",
        f"- Negative-spread ticks: {int(t['negative_spread'].fillna(0).sum())}; "
        f"zero-spread ticks: {int(t['zero_spread'].fillna(0).sum())}",
        "",
        "## Distributions (present sessions)",
        "",
        "| Metric | min | p50 | p95 | p99 | max |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name, col in (
        ("ticks per session", "n_ticks"),
        ("max intra-session gap (min)", "max_gap_min"),
        ("close staleness (min)", "close_staleness_min"),
    ):
        s = t.loc[t["present"], col]
        q = s.quantile([0, 0.5, 0.95, 0.99, 1.0]).to_numpy()
        lines.append(f"| {name} | " + " | ".join(f"{v:.1f}" for v in q) + " |")
    lines += [
        "",
        "## Coverage by year",
        "",
        "| Year | Expected | Present | Valid | % valid |",
        "| --- | --- | --- | --- | --- |",
    ]
    for year, r in yearly.iterrows():
        lines.append(
            f"| {year} | {int(r['expected'])} | {int(r['present'])} | {int(r['valid'])} "
            f"| {100 * r['valid'] / r['expected']:.1f} |"
        )
    lines += [
        "",
        "## Coverage by month",
        "",
        "| Month | Expected | Present | Valid | % valid | Gap sessions | Tick errors |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for month, r in m.iterrows():
        lines.append(
            f"| {month} | {int(r['expected'])} | {int(r['present'])} | {int(r['valid'])} "
            f"| {100 * r['valid_fraction']:.1f} | {int(r['gap_sessions'])} "
            f"| {int(r['tick_errors'])} |"
        )
    missing = [d.date().isoformat() for d in t.index[~t["present"]]]
    lines += ["", f"## Missing weekday sessions ({len(missing)})", "", ", ".join(missing) or "none"]
    gap_days = t.index[t["n_gaps_over"].fillna(0) > 0]
    lines += [
        "",
        f"## Sessions with intra-session gaps over threshold ({len(gap_days)})",
        "",
        ", ".join(f"{d.date()} (max {t.loc[d, 'max_gap_min']:.0f} min)" for d in gap_days[:200])
        or "none",
    ]
    errs = {k: v.errors for k, v in cov.stream.issues.items() if v.errors}
    warns = {k: v.warnings for k, v in cov.stream.issues.items() if v.warnings}
    lines += ["", "## Tick-level validation", "", f"- Months with errors: {len(errs)}"]
    lines += [f"  - {k}: {'; '.join(v)}" for k, v in errs.items()]
    lines += [f"- Months with warnings: {len(warns)}"]
    lines += [f"  - {k}: {'; '.join(v)}" for k, v in list(warns.items())[:50]]
    lines += [
        "",
        f"## Spread statistics (USD/oz, histogram bin {0.01}; quantiles are upper bin edges)",
        "",
        "| Year | Ticks | p05 | p25 | p50 | p75 | p95 | p99 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
        *_spread_rows(cov),
        "",
        "By UTC hour (all years):",
        "",
        "| Hour | Ticks | p50 | p95 |",
        "| --- | --- | --- | --- |",
        *_hour_rows(cov),
        "",
        "## Development-start proposal",
        "",
        f"Rule (declared before data): first month from which every later readable month has "
        f">= {MIN_VALID_FRACTION:.0%} valid sessions and no tick-level errors.",
        "",
        f"**Proposed development_start: {proposal or 'none satisfies the rule'}**"
        + (f" (first day {month_key_to_start(proposal)})" if proposal else ""),
        "",
        "Derived from coverage only; no returns or performance were examined.",
        "",
    ]
    return "\n".join(lines)
