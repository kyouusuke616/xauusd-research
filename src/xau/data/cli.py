"""Phase 1 command line: ``ingest`` (clamped to development+validation) and ``coverage``.

    uv run --locked python -m xau.data.cli ingest --start 2003-05-01 --end 2021-11-01 \
        --price-scale 1000 --terms-version "<recorded review>" --manifest manifest_phase1.json
    uv run --locked python -m xau.data.cli coverage --manifest manifest_phase1.json

``--price-scale`` and ``--terms-version`` have no defaults: both must be verified/recorded first.
The end is clamped so the embargo and the final band are never requested in Phase 1.
"""

from __future__ import annotations

import argparse
import hashlib
from datetime import UTC, date, datetime, time
from pathlib import Path

from xau.config import load_protocol
from xau.data.audit import audit_text
from xau.data.coverage import build_coverage, render_markdown
from xau.data.dukascopy import http_fetcher
from xau.data.guard import clamp_end_exclusive
from xau.data.ingest import IngestRequest, ingest
from xau.data.manifest import verify_manifest
from xau.data.validation import Thresholds

ROOT = Path(__file__).resolve().parents[3]


def _utc(day: date) -> datetime:
    return datetime.combine(day, time(0), tzinfo=UTC)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="xau.data.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    ing = sub.add_parser("ingest")
    ing.add_argument("--start", type=date.fromisoformat, required=True)
    ing.add_argument("--end", type=date.fromisoformat, required=True, help="exclusive")
    ing.add_argument("--price-scale", type=float, required=True)
    ing.add_argument("--terms-version", required=True)
    ing.add_argument("--manifest", required=True)
    ing.add_argument("--min-interval", type=float, default=0.5, help="seconds between requests")
    ing.add_argument(
        "--include-weekend",
        action="store_true",
        help="also request hours inside the weekend closure (default: skipped, recorded)",
    )
    aud = sub.add_parser("audit", help="print sample-audit facts from a manifest (no research)")
    aud.add_argument("--manifest", required=True)
    cov = sub.add_parser("coverage")
    cov.add_argument("--manifest", required=True)
    cov.add_argument("--out", type=Path, default=ROOT / "reports" / "coverage_report.md")
    for p in (ing, cov, aud):
        p.add_argument("--data-dir", type=Path, default=ROOT / "data")
        p.add_argument("--protocol", type=Path, default=ROOT / "configs" / "protocol.yaml")
    args = parser.parse_args(argv)
    bands = load_protocol(args.protocol).bands

    if args.cmd == "ingest":
        end = min(args.end, clamp_end_exclusive(bands))
        if end != args.end:
            print(f"end clamped to {end}: embargo and final band are not requested in Phase 1")
        request = IngestRequest(
            "XAUUSD",
            _utc(args.start),
            _utc(end),
            args.price_scale,
            "dukascopy",
            args.terms_version,
            skip_weekend=not args.include_weekend,
        )
        ingest(
            request,
            http_fetcher(min_interval=args.min_interval),
            args.data_dir,
            args.manifest,
            progress=lambda i, n: print(f"hour {i}/{n}", flush=True),
        )
        print(f"manifest written: {args.data_dir / args.manifest}")
        return 0

    manifest_path = args.data_dir / args.manifest
    if args.cmd == "audit":
        verify_manifest(manifest_path, args.data_dir)
        print(audit_text(args.data_dir, bands))
        return 0
    verify_manifest(manifest_path, args.data_dir)  # hashes must match before any analysis
    digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    cov_result = build_coverage(args.data_dir, bands, Thresholds())
    note = f"manifest `{args.manifest}` (file sha256 `{digest}`), hashes verified"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_markdown(cov_result, bands, note), encoding="utf-8")
    print(f"report written: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
