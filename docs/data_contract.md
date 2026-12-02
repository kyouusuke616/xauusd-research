# XAU-001 data contract

Status: contract frozen in Phase 0. **No real data has been downloaded, inspected or accepted** (Phase 1 tooling exists; the first real download was blocked by HTTP 429 from the provider, see README). Claims about the source below are assumptions to verify against a sample in Phase 1, not facts established here.

## Source

Candidate: Dukascopy historical tick data for XAUUSD (bid/ask quotes). Terms of use and redistribution rights must be reviewed and recorded in the manifest before ingestion; raw and processed data are never committed to Git (`data/raw/` and `data/processed/` are ignored).

**Known limitation.** The source provides no historical `available_at` (publication time of each observation). A download timestamp proves when we obtained bytes, not when a quote was available to a trader, and data may be revised or backfilled by the provider without notice. This dataset therefore **cannot prove point-in-time availability**. The assumption "session `D` is usable at `close(D)`" is a modelling assumption, stated in every report.

## Timestamps

| Field | Meaning | Source |
| --- | --- | --- |
| `ts_utc` | quote time, timezone-aware UTC, millisecond resolution | source |
| `observed_at` | same as `ts_utc` for quotes (market observation time) | derived |
| `available_at` | publication time | **not supplied**; recorded as null, never inferred |
| `retrieved_at` | UTC time the bytes were fetched | recorded at ingestion |
| `ingested_at` | UTC time of processing | recorded at ingestion |
| `session_date` | New York date of the 17:00 close that ends the session (see [calendar decision](calendar_decision.md)) | derived |

All times are stored in UTC; local time conversion happens only in the calendar module with IANA `America/New_York`. Source time zone (expected UTC for hourly files) is verified on a sample and recorded in the manifest.

## Tick schema (processed)

| Column | Type | Rule |
| --- | --- | --- |
| `ts_utc` | datetime64[ms, UTC] | strictly increasing within a file; duplicates rejected |
| `bid` | float64 | finite, `> 0` (USD per troy ounce) |
| `ask` | float64 | finite, `> 0`, `ask >= bid` |
| `bid_volume` | float64 | finite, `>= 0`; unit as documented by the source, not interpreted |
| `ask_volume` | float64 | finite, `>= 0`; same caveat |
| `source` | string | provider identity, or `synthetic:*` for test fixtures |

The decoded price scale (the source stores integer prices scaled by a point factor) is recorded in the manifest and verified in the sample audit. Volume is quote-size information, not traded volume, and is not used as a feature in XAU-001.

## Raw snapshot, processed table and manifest

- **Raw:** exact source bytes, one file per source unit, stored unchanged under `data/raw/`; per-file SHA-256.
- **Processed:** Parquet with the canonical column order, partitioned by calendar month, under `data/processed/`; per-file SHA-256.
- **Manifest** (JSON, SHA-256 of its own canonical serialization recorded alongside): provider, instrument, request bounds, source terms version, price scale, time-zone verification note, `retrieved_at`, `ingested_at`, processing version, code commit, raw and processed file hashes, row counts per file, min and max timestamps, calendar rule version, and the validation summary. Existing paths are never overwritten; a conflicting write fails. Reload recomputes both hashes and revalidates. Missing and dirty states are recorded, not hidden.

## Validations (errors unless marked warning)

1. Schema, dtypes and column order exact; timezone-aware UTC timestamps.
2. Strictly increasing timestamps; duplicate timestamps rejected (identical duplicate rows are counted and reported, conflicting ones are errors). No silent deduplication.
3. Non-finite or non-positive bid or ask; negative volumes.
4. **Negative spread** (`ask < bid`) is an error. A zero spread is a warning with counts. Spread statistics (median, quantiles, by hour) are reported for the cost model; no value is assumed.
5. **Gaps:** intra-session tick gaps above `max_tick_gap_minutes` are flagged per session; weekday sessions with no ticks are errors unless listed in the frozen exceptions file; ticks inside the weekend closure are warnings.
6. Session coverage versus the expected weekday set, per month; partial first or last periods are errors unless the request bounds are narrowed explicitly.
7. Large price jumps between consecutive ticks beyond a frozen multiple of the local spread are flagged for review (warning); flags never alter prices.
8. Daily-close staleness: the last tick before each cut older than `max_close_staleness_minutes` marks the session `stale_close`; no forward fill.

Errors stop ingestion. Warnings are written to the validation report and carried into the manifest. Provider outage is an error, never a zero return.

## Phase 1 acceptance gate

Before any model is trained on real data: sample audit of a short window including a DST transition week and a holiday week; recording of terms of use; time-zone and price-scale verification; full-range validation report; manifest and hashes committed (hashes only, not data); owner approval. A passed schema test is a software result, not permission to claim historical performance.

## Reproducibility

Ingestion is a deterministic function of the raw bytes and the processing version. `uv.lock` is committed. Seeds are fixed in the configs. Synthetic fixtures used by tests are generated by seeded code, labelled `synthetic:` in the `source` column, and contain no market information.
