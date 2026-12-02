"""SYNTHETIC data only: software behaviour of validation, coverage and band sealing."""

import re
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from fixtures.synthetic import SYNTHETIC_SOURCE, synthetic_ticks

from xau.data.calendar import expected_sessions
from xau.data.coverage import (
    build_coverage,
    propose_development_start,
    render_markdown,
    summarize,
)
from xau.data.guard import clamp_end_exclusive, readable_in_phase1
from xau.data.schema import validate_ticks
from xau.data.validation import SessionStream, Thresholds, hist_quantile
from xau.evaluation.walk_forward import Bands

BANDS = Bands(date(2005, 3, 31), date(2005, 5, 31), date(2006, 7, 1), embargo_months=13)
TH = Thresholds(min_ticks_per_session=3)


def _months(ticks: pd.DataFrame) -> dict[str, pd.DataFrame]:
    key = ticks["ts_utc"].dt.strftime("%Y-%m")
    return {k: g.reset_index(drop=True) for k, g in ticks.groupby(key)}


def _stream(ticks: pd.DataFrame, th: Thresholds = TH) -> SessionStream:
    stream = SessionStream(th)
    for month, frame in _months(ticks).items():
        stream.feed(month, frame)
    stream.finish()
    return stream


def _jan_sessions() -> list[date]:
    return expected_sessions(date(2005, 1, 3), date(2005, 1, 28))


def test_clean_synthetic_data_has_full_valid_coverage() -> None:
    cov = summarize(_stream(synthetic_ticks(_jan_sessions())), ["2005-01"], [], TH)
    assert len(cov.sessions) == 20 and cov.sessions["valid"].all()
    assert propose_development_start(cov.monthly) == "2005-01"


def test_missing_weekday_session_is_reported_not_filled() -> None:
    sessions = [d for d in _jan_sessions() if d != date(2005, 1, 12)]
    cov = summarize(_stream(synthetic_ticks(sessions)), ["2005-01"], [], TH)
    assert not cov.sessions.loc[pd.Timestamp("2005-01-12"), "present"]
    assert cov.monthly.loc["2005-01", "valid"] == 19
    assert "2005-01-12" in render_markdown(cov, BANDS, "synthetic")


def test_gap_staleness_weekend_and_negative_spread_flagged() -> None:
    ticks = synthetic_ticks(_jan_sessions())
    day = ticks.index[ticks["ts_utc"].dt.date == date(2005, 1, 11)]
    ticks = ticks.drop(day[1:4]).reset_index(drop=True)  # 90 min hole inside one session
    stream = _stream(ticks)
    by_day = {s.session.date(): s for s in stream.sessions}
    assert by_day[date(2005, 1, 11)].n_gaps_over >= 1
    assert by_day[date(2005, 1, 12)].n_gaps_over == 0

    neg = synthetic_ticks(_jan_sessions())
    neg.loc[3, ["bid", "ask"]] = [neg.loc[3, "ask"], neg.loc[3, "bid"]]
    s = _stream(neg)
    assert s.issues["2005-01"].errors and any(
        "negative spread" in e for e in s.issues["2005-01"].errors
    )
    cov = summarize(s, ["2005-01"], [], TH)
    assert not cov.sessions["valid"].all()

    stale = synthetic_ticks(_jan_sessions()[:3])
    stale["ts_utc"] -= pd.Timedelta(hours=2)
    cov = summarize(_stream(stale), ["2005-01"], [], TH)
    assert not cov.sessions["valid"].any()  # close older than the reporting staleness limit


def test_weekend_ticks_counted_and_jumps_flagged_but_prices_untouched() -> None:
    ticks = synthetic_ticks(expected_sessions(date(2005, 1, 3), date(2005, 1, 7)))
    sat = ticks.iloc[[-1]].copy()
    sat["ts_utc"] = pd.Timestamp("2005-01-08 12:00", tz="UTC").as_unit("ms")
    ticks = pd.concat([ticks, sat], ignore_index=True)
    ticks.loc[10, ["bid", "ask"]] = [500.0, 500.2]  # absurd jump versus a 0.2 spread
    before = ticks.copy()
    stream = _stream(ticks)
    assert sum(s.weekend_ticks for s in stream.sessions) == 1
    assert sum(s.jumps for s in stream.sessions) >= 1
    pd.testing.assert_frame_equal(ticks, before)  # never altered


def test_session_straddling_a_month_boundary_is_joined() -> None:
    d = date(2005, 2, 1)
    ticks = synthetic_ticks([d])
    early = ticks.iloc[[0]].copy()
    early["ts_utc"] = pd.Timestamp("2005-01-31 23:00", tz="UTC").as_unit(
        "ms"
    )  # 18:00 NY: session d
    ticks = pd.concat([early, ticks], ignore_index=True)
    stream = _stream(ticks)
    assert len(_months(ticks)) == 2 and len(stream.sessions) == 1
    assert stream.sessions[0].n_ticks == 7


def test_duplicate_rows_identical_warn_conflicting_error() -> None:
    t = synthetic_ticks(_jan_sessions()[:2])
    same = pd.concat([t.iloc[:3], t.iloc[[2]], t.iloc[3:]], ignore_index=True)
    r = validate_ticks(same)
    assert r.ok and any("identical duplicate" in w for w in r.warnings)
    conflict = same.copy()
    conflict.loc[3, "bid"] -= 0.5
    assert any("conflicting" in e for e in validate_ticks(conflict).errors)


def test_development_start_requires_all_later_months_complete() -> None:
    idx = ["2005-01", "2005-02", "2005-03", "2005-04"]
    monthly = pd.DataFrame(
        {"valid_fraction": [1.0, 0.5, 1.0, 1.0], "tick_errors": [0, 0, 0, 0]}, index=idx
    )
    assert propose_development_start(monthly) == "2005-03"
    monthly["valid_fraction"] = [1.0, 1.0, 1.0, 0.2]
    assert propose_development_start(monthly) is None


def test_spread_histogram_quantiles() -> None:
    stream = _stream(synthetic_ticks(_jan_sessions()))
    h = stream.spreads[2005].overall
    assert int(h.sum()) == 20 * 6 and np.isclose(hist_quantile(h, 0.5), 0.21, atol=0.011)


def test_sealed_months_are_never_opened(tmp_path: Path) -> None:
    ticks_dir = tmp_path / "processed" / "ticks"
    ticks_dir.mkdir(parents=True)
    for month, frame in _months(synthetic_ticks(_jan_sessions())).items():
        frame.to_parquet(ticks_dir / f"{month}.parquet", index=False)
    for sealed in ("2005-06", "2006-07", "2006-08"):  # embargo + final: garbage would raise if read
        (ticks_dir / f"{sealed}.parquet").write_bytes(b"not parquet")
    cov = build_coverage(tmp_path, BANDS, TH)
    assert sorted(cov.skipped_sealed) == ["2005-06", "2006-07", "2006-08"]
    assert readable_in_phase1("2005-05", BANDS) and not readable_in_phase1("2005-06", BANDS)
    assert clamp_end_exclusive(BANDS) == date(2005, 6, 1)
    text = render_markdown(cov, BANDS, "synthetic")
    assert SYNTHETIC_SOURCE and "Proposed development_start: 2005-01" in text


def test_phase1_modules_do_not_reference_final_band() -> None:
    src = Path(__file__).resolve().parents[2] / "src" / "xau" / "data"
    for name in ("validation.py", "coverage.py", "cli.py"):
        code = (src / name).read_text(encoding="utf-8")
        assert not re.search(r"final_start|\.phase_of|label_cutoff", code), name


def test_report_contains_no_return_or_performance_terms() -> None:
    cov = summarize(_stream(synthetic_ticks(_jan_sessions())), ["2005-01"], [], TH)
    text = render_markdown(cov, BANDS, "synthetic").lower()
    for word in ("sharpe", "log return", "pnl", "drawdown"):
        assert word not in text
