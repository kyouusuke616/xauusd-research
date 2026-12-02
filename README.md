# XAUUSD research (XAU-001)

Reproducible research on XAUUSD risk forecasting (EWMA, GARCH(1,1), HAR-RV and a Gaussian HMM with
filtered probabilities) and, as a secondary stage, a volatility-targeted TSMOM net of costs.
A negative result is a valid result. **Phase 1 (in progress): validation, coverage-report tooling and band sealing are implemented and
tested on synthetic data. No real data has been downloaded yet (see below) and no model has been
trained; no performance claim is made.**

- [Research protocol](docs/research_protocol.md)
- [Data contract](docs/data_contract.md)
- [Calendar decision](docs/calendar_decision.md)

## Reproduce

```bash
uv sync --locked --all-groups
uv run --locked ruff check . && uv run --locked ruff format --check .
uv run --locked mypy src
uv run --locked pytest
```

Test fixtures are seeded and labelled `synthetic:`; they carry no market information.

## Phase 1 status

Real ingestion has **not** run in the cloud session: `datafeed.dukascopy.com` answered HTTP 429 to
every request. Run it on a machine the provider does not throttle (needs `uv`; expect a few GB of
disk, to be measured on the sample). `http_fetcher` backs off on 429 and raises `RateLimitedError`
if it persists (never recorded as missing data).

1. **Sample audit** (a DST-transition week and a holiday week, separate directory). Record the terms
   review in `--terms-version` first; `--price-scale` is unverified (Dukascopy XAUUSD is commonly
   1000, confirm with the `audit` output: the mid must look like gold in USD/oz).

```bash
uv run --locked python -m xau.data.cli ingest --data-dir data/sample --start 2021-03-08 \
  --end 2021-03-15 --price-scale 1000 --terms-version "<recorded terms review>" \
  --manifest sample_dst.json
uv run --locked python -m xau.data.cli audit --data-dir data/sample --manifest sample_dst.json
```

   Repeat with `--start 2020-12-21 --end 2020-12-29 --manifest sample_holiday.json` into a fresh
   `--data-dir` (e.g. `data/sample_holiday`), since processed files are never overwritten.

2. **Full run** (resumable; weekend-closure hours are skipped and recorded, `--include-weekend`
   requests them; `--min-interval` is seconds between requests, raise it if you see 429s):

```bash
uv run --locked python -m xau.data.cli ingest --start 2003-05-01 --end 2021-11-01 \
  --price-scale 1000 --terms-version "<recorded terms review>" --manifest manifest_phase1.json
uv run --locked python -m xau.data.cli coverage --manifest manifest_phase1.json
```

The start date is a guess at the earliest available hour: hours the source does not have are
recorded as `missing`, never invented. `ingest` clamps the end to the validation end, so the embargo
and final band are never requested, and `coverage` only opens months up to `validation_end`.
`development_start` and the calendar thresholds in `configs/protocol.yaml` stay `null` until the
coverage report exists. After the run, commit `data/manifest_phase1.json` and
`reports/coverage_report.md` (hashes and report only, never the data).
