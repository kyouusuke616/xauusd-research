from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest
from fixtures.synthetic import synthetic_bi5

from xau.data.dukascopy import hour_relpath
from xau.data.ingest import IngestRequest, ingest
from xau.data.manifest import ManifestError, sha256_file, verify_manifest

START = datetime(2022, 3, 7, 0, tzinfo=UTC)
END = datetime(2022, 3, 7, 4, tzinfo=UTC)
GOOD = synthetic_bi5([(0, 1000100, 1000000, 1.0, 1.0), (1000, 1000200, 1000100, 1.0, 1.0)])
NEG = synthetic_bi5([(0, 1000000, 1000100, 1.0, 1.0)])


def req() -> IngestRequest:
    return IngestRequest("XAUUSD", START, END, 1000.0, "synthetic:bi5", "synthetic:terms-v0")


def fetcher(payloads: dict[int, bytes | None]):  # type: ignore[no-untyped-def]
    calls: list[str] = []

    def fetch(url: str) -> bytes | None:
        calls.append(url)
        hour = int(url.rsplit("/", 1)[1][:2])
        return payloads[hour]

    fetch.calls = calls  # type: ignore[attr-defined]
    return fetch


def clock():  # type: ignore[no-untyped-def]
    return lambda: datetime(2026, 1, 1, tzinfo=UTC)


def test_ingest_roundtrip(tmp_path: Path) -> None:
    f = fetcher({0: GOOD, 1: b"", 2: None, 3: GOOD})
    m = ingest(req(), f, tmp_path, "m.json", clock())
    verify_manifest(tmp_path / "m.json", tmp_path)
    meta = m["metadata"]
    assert sorted(meta["hour_status"].values()) == ["empty", "missing", "ok", "ok"]
    assert meta["rows"]["processed/ticks/2022-03.parquet"] == 4
    assert meta["processing_version"] and meta["ingested_at"] and meta["retrieved_at"]
    # raw bytes intact and hashed
    rel = "raw/" + hour_relpath("XAUUSD", START)
    assert (tmp_path / rel).read_bytes() == GOOD and m["files"][rel] == sha256_file(tmp_path / rel)
    table = pd.read_parquet(tmp_path / "processed/ticks/2022-03.parquet")
    assert list(table["bid"][:2]) == [1000.0, 1000.1]
    assert not any(h.startswith("http") for h in meta["hour_status"])


def test_never_overwrites(tmp_path: Path) -> None:
    f = fetcher({0: GOOD, 1: GOOD, 2: GOOD, 3: GOOD})
    ingest(req(), f, tmp_path, "m.json", clock())
    with pytest.raises(ManifestError, match="already exists"):
        ingest(req(), f, tmp_path, "m2.json", clock())


def test_validation_error_recorded_then_raised(tmp_path: Path) -> None:
    f = fetcher({0: NEG, 1: None, 2: None, 3: None})
    with pytest.raises(ManifestError, match="negative spread"):
        ingest(req(), f, tmp_path, "m.json", clock())
    m = verify_manifest(tmp_path / "m.json", tmp_path)
    assert m["metadata"]["validation"]["2022-03"]["errors"]


def test_unaligned_bounds_rejected(tmp_path: Path) -> None:
    bad = IngestRequest("XAUUSD", datetime(2022, 3, 7, 0, 30, tzinfo=UTC), END, 1000.0, "s", "t")
    with pytest.raises(ValueError):
        ingest(bad, fetcher({}), tmp_path, "m.json", clock())


def test_ingest_resumes_from_existing_raw_without_overwriting(tmp_path: Path) -> None:
    f1 = fetcher({0: GOOD, 1: b"", 2: None, 3: GOOD})
    first = fetcher({0: GOOD, 1: None, 2: None, 3: None})
    ingest(req(), first, tmp_path, "m1.json", clock())
    # simulate interruption: processed + manifest removed, raw kept
    (tmp_path / "m1.json").unlink()
    (tmp_path / "processed/ticks/2022-03.parquet").unlink()
    ingest(req(), f1, tmp_path, "m2.json", clock())
    assert len(f1.calls) == 3  # hour 0 reused from disk, not refetched  # type: ignore[attr-defined]
    rel = "raw/" + hour_relpath("XAUUSD", START)
    assert (tmp_path / rel).read_bytes() == GOOD


def test_weekend_hours_are_skipped_and_recorded(tmp_path: Path) -> None:
    sat = datetime(2022, 3, 5, 0, tzinfo=UTC)  # Saturday
    r = IngestRequest(
        "XAUUSD", sat, datetime(2022, 3, 5, 3, tzinfo=UTC), 1000.0, "synthetic:bi5", "t", True
    )
    f = fetcher({0: GOOD, 1: GOOD, 2: GOOD})
    m = ingest(r, f, tmp_path, "m.json", clock())
    assert f.calls == []  # type: ignore[attr-defined]
    assert set(m["metadata"]["hour_status"].values()) == {"skipped_weekend"}
    assert m["metadata"]["skip_weekend"] is True


def test_weekday_edges_not_skipped(tmp_path: Path) -> None:
    # Friday 17:00 NY (22:00 UTC, EST) hour holds the close tick; Sunday 17:00 NY reopens
    fri = datetime(2022, 3, 4, 22, tzinfo=UTC)
    sun = datetime(2022, 3, 6, 22, tzinfo=UTC)
    from xau.data.ingest import _in_closure

    assert not _in_closure(fri) and not _in_closure(sun)
    assert _in_closure(datetime(2022, 3, 4, 23, tzinfo=UTC))
    assert _in_closure(datetime(2022, 3, 6, 21, tzinfo=UTC))
