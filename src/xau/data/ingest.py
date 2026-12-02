"""Ingestion: raw bytes intact + SHA-256, monthly Parquet, immutable manifest (data contract)."""

from __future__ import annotations

import io
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from xau.data.calendar import in_weekend_closure
from xau.data.dukascopy import Fetcher, decode_bi5, hour_relpath, hour_url
from xau.data.manifest import ManifestError, build_manifest, write_manifest
from xau.data.schema import ValidationReport, validate_ticks

PROCESSING_VERSION = "xau-ingest-1"
CALENDAR_RULE_VERSION = "docs/calendar_decision.md@phase0"


@dataclass(frozen=True)
class IngestRequest:
    instrument: str
    start: datetime  # inclusive, UTC, hour-aligned
    end: datetime  # exclusive, UTC, hour-aligned
    price_scale: float
    source: str
    terms_version: str  # recorded terms-of-use review; required, never defaulted
    skip_weekend: bool = False  # skip hours wholly inside the weekend closure (not requested)


def _write_exclusive(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as handle:
            handle.write(data)
    except FileExistsError as exc:
        raise ManifestError(f"{path} already exists; refusing to overwrite") from exc


def _hours(start: datetime, end: datetime) -> list[datetime]:
    for bound in (start, end):
        if bound.tzinfo is None or bound.minute or bound.second or bound.microsecond:
            raise ValueError("bounds must be timezone-aware and hour-aligned")
    count = int((end - start) / timedelta(hours=1))
    return [start + timedelta(hours=i) for i in range(count)]


def _in_closure(hour: datetime) -> bool:
    """True when the whole UTC hour lies inside the weekend closure (Fri 17:00 NY, Sun 17:00 NY)."""
    edges = pd.DatetimeIndex([hour, hour + timedelta(minutes=59, seconds=59, milliseconds=999)])
    return bool(in_weekend_closure(edges).all())


def _git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def ingest(
    request: IngestRequest,
    fetcher: Fetcher,
    data_dir: Path,
    manifest_name: str,
    now: Callable[[], datetime] | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """Download hourly files, store raw bytes unchanged, write monthly Parquet and a manifest.

    Hours the source reports absent (404) are recorded as ``missing``; zero-byte files as
    ``empty``. Validation errors are recorded in the manifest and raised after writing, so the
    dirty state stays inspectable. Existing files are never overwritten.
    """
    clock = now or (lambda: datetime.now(UTC))
    raw_dir = data_dir / "raw"
    files: list[Path] = []
    hour_status: dict[str, str] = {}
    frames: dict[str, list[pd.DataFrame]] = {}
    retrieved: dict[str, str] = {}
    all_hours = _hours(request.start, request.end)
    for i, hour in enumerate(all_hours):
        if progress and i % 500 == 0:
            progress(i, len(all_hours))
        rel = hour_relpath(request.instrument, hour)
        if request.skip_weekend and _in_closure(hour):
            hour_status[rel] = "skipped_weekend"
            continue
        existing = raw_dir / rel
        if existing.exists():  # resume after an interrupted run: reuse, never overwrite
            cached = existing.read_bytes()
            retrieved[rel] = datetime.fromtimestamp(existing.stat().st_mtime, UTC).isoformat()
            files.append(Path("raw") / rel)
            hour_status[rel] = "ok" if cached else "empty"
            frames.setdefault(hour.strftime("%Y-%m"), []).append(
                decode_bi5(cached, hour, request.price_scale, request.source)
            )
            continue
        raw = fetcher(hour_url(request.instrument, hour))
        if raw is None:
            hour_status[rel] = "missing"
            continue
        retrieved[rel] = clock().isoformat()
        _write_exclusive(raw_dir / rel, raw)
        files.append(Path("raw") / rel)
        hour_status[rel] = "ok" if raw else "empty"
        frames.setdefault(hour.strftime("%Y-%m"), []).append(
            decode_bi5(raw, hour, request.price_scale, request.source)
        )
    ingested_at = clock().isoformat()
    validation: dict[str, dict[str, list[str]]] = {}
    rows: dict[str, int] = {}
    bounds: dict[str, list[str]] = {}
    for month, parts in sorted(frames.items()):
        table = pd.concat(parts, ignore_index=True)
        report: ValidationReport = (
            validate_ticks(table) if len(table) else ValidationReport(warnings=["no ticks"])
        )
        rel_parquet = Path("processed") / "ticks" / f"{month}.parquet"
        buf = io.BytesIO()
        table.to_parquet(buf, engine="pyarrow", index=False)
        _write_exclusive(data_dir / rel_parquet, buf.getvalue())
        files.append(rel_parquet)
        validation[month] = {"errors": report.errors, "warnings": report.warnings}
        rows[str(rel_parquet)] = len(table)
        if len(table):
            bounds[str(rel_parquet)] = [
                table["ts_utc"].min().isoformat(),
                table["ts_utc"].max().isoformat(),
            ]
    metadata = {
        "provider": "dukascopy",
        "instrument": request.instrument,
        "request_start": request.start.isoformat(),
        "request_end_exclusive": request.end.isoformat(),
        "terms_version": request.terms_version,
        "price_scale": request.price_scale,
        "source_label": request.source,
        "timezone_note": "assumed UTC; verify in sample audit",
        "retrieved_at": retrieved,
        "ingested_at": ingested_at,
        "processing_version": PROCESSING_VERSION,
        "calendar_rule_version": CALENDAR_RULE_VERSION,
        "code_commit": _git_commit(),
        "skip_weekend": request.skip_weekend,
        "hour_status": hour_status,
        "rows": rows,
        "timestamp_bounds": bounds,
        "validation": validation,
    }
    manifest = build_manifest(data_dir, files, metadata)
    write_manifest(data_dir / manifest_name, manifest)
    failed = {m: v["errors"] for m, v in validation.items() if v["errors"]}
    if failed:
        raise ManifestError(f"validation errors recorded in {manifest_name}: {failed}")
    return manifest
