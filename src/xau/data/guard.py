"""Band sealing for data access: Phase 1 code may only read months up to ``validation_end``.

Coverage and validation never need the embargo or the final band, and must not read them: the
final band is opened once, by the experiment registry, after the freeze (research protocol).
"""

from __future__ import annotations

from datetime import date

from xau.evaluation.walk_forward import Bands


def month_key_to_start(month: str) -> date:
    year, mon = month.split("-")
    return date(int(year), int(mon), 1)


def readable_in_phase1(month: str, bands: Bands) -> bool:
    """True when the whole month lies inside development or validation."""
    start = month_key_to_start(month)
    nxt = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return nxt.toordinal() - 1 <= bands.validation_end.toordinal()


def clamp_end_exclusive(bands: Bands) -> date:
    """First day not downloadable in Phase 1 (day after ``validation_end``)."""
    return date.fromordinal(bands.validation_end.toordinal() + 1)
