"""Sample-audit facts (price scale, time zone, spreads, weekend activity). Descriptive only."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from xau.data.calendar import NY, in_weekend_closure
from xau.data.coverage import load_months
from xau.evaluation.walk_forward import Bands


def audit_text(data_dir: Path, bands: Bands) -> str:
    months, sealed = load_months(data_dir, bands)
    out = [f"months read: {months}", f"sealed months not opened: {sealed}"]
    for month in months:
        t = pd.read_parquet(data_dir / "processed" / "ticks" / f"{month}.parquet")
        if t.empty:
            out.append(f"{month}: no ticks")
            continue
        idx = pd.DatetimeIndex(t["ts_utc"])
        spread = t["ask"] - t["bid"]
        mid = (t["bid"] + t["ask"]) / 2
        wk = int(in_weekend_closure(idx).sum())
        fri = idx[(idx.tz_convert(NY).weekday == 4)]
        sun = idx[(idx.tz_convert(NY).weekday == 6)]
        out += [
            f"{month}: ticks={len(t)} first={idx[0]} last={idx[-1]}",
            f"  mid min/median/max = {mid.min():.3f} / {mid.median():.3f} / {mid.max():.3f}",
            f"  spread median/p95/max = {spread.median():.3f} / "
            f"{spread.quantile(0.95):.3f} / {spread.max():.3f}; zero={int((spread == 0).sum())}",
            f"  ticks inside weekend closure: {wk}",
            f"  last Friday tick (UTC): {fri.max() if len(fri) else 'n/a'}",
            f"  first Sunday tick (UTC): {sun.min() if len(sun) else 'n/a'}",
        ]
    out.append(
        "Check: mid should look like gold in USD/oz (price scale); the last Friday tick should sit "
        "near the 17:00 New York close (21:00/22:00 UTC) and the first Sunday tick near "
        "22:00/23:00 UTC (time zone)."
    )
    return "\n".join(out)
