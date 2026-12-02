import re
from pathlib import Path

import pytest

from xau.config import ConfigError, load_costs, load_protocol

ROOT = Path(__file__).resolve().parents[2]


def test_protocol_loads_and_matches_document() -> None:
    p = load_protocol(ROOT / "configs" / "protocol.yaml")
    doc = (ROOT / "docs" / "research_protocol.md").read_text(encoding="utf-8")
    assert p.protocol_id == "XAU-001"
    assert p.horizons == (5, 20)
    assert p.bootstrap_block >= 20
    assert p.attempt_budget == 12 and p.sessions_per_year == 260
    for d in (p.bands.validation_end, p.bands.final_start, p.bands.development_end):
        assert d.isoformat() in doc
    assert "13 calendar months" in doc
    assert re.search(r"10,000 repetitions", doc) and p.bootstrap_repetitions == 10_000


def test_cost_placeholders_are_refused_when_completeness_required() -> None:
    assert load_costs(ROOT / "configs" / "costs.yaml", require_complete=False)
    with pytest.raises(ConfigError):
        load_costs(ROOT / "configs" / "costs.yaml", require_complete=True)
