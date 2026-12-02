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

Real ingestion has **not** run: the Dukascopy host (`datafeed.dukascopy.com`) was reachable but
answered HTTP 429 to every request from the build environment. `http_fetcher` now backs off on 429
and raises `RateLimitedError` if it persists (never recorded as missing data). Once a network path
works, from a machine or environment the provider does not throttle:

```bash
uv run --locked python -m xau.data.cli ingest --start <first-hour-date> --end 2021-11-01 \
  --price-scale <verified-scale> --terms-version "<recorded terms review>" --manifest manifest_phase1.json
uv run --locked python -m xau.data.cli coverage --manifest manifest_phase1.json
```

`ingest` is resumable (existing raw files are reused, never overwritten) and clamps the end to the
validation end, so the embargo and final band are never requested; `coverage` only opens months up
to `validation_end`. `development_start` and the calendar thresholds in `configs/protocol.yaml`
stay `null` until the coverage report exists.
