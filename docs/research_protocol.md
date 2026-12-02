# XAU-001 research protocol

Status: **frozen at Phase 0, before any real data is downloaded or any model is trained.** Structure follows MRI-001. Machine-readable parameters live in `configs/protocol.yaml`; a test (`tests/unit/test_protocol_config.py`) checks that this document and the config agree. Any change after the first real-data evaluation requires a new protocol version (XAU-002) with only future data as its final period.

## Question and preregistered decisions

**Question.** Do volatility models (EWMA, GARCH(1,1), HAR-RV) and a regime model (Gaussian HMM using *filtered* state probabilities) improve XAUUSD risk forecasts over the next 5 and 20 sessions, and, as a separate secondary stage, does a time-series momentum rule (TSMOM) with volatility targeting add value net of costs?

**Null hypothesis (stage 1, risk forecasting).** For each horizon `h` in {5, 20}, the regime candidate has no lower mean out-of-sample QLIKE for variance forecasts, and no lower mean Brier score for high-volatility event probabilities, than the best prespecified conventional baseline selected on the validation band.

**Null hypothesis (stage 2, trading, secondary).** Net of costs, the volatility-targeted TSMOM has no higher out-of-sample Sharpe ratio than the passive volatility-targeted long-only comparator on the final band.

An improvement is exploratory unless its paired uncertainty interval excludes zero on the untouched final band. A failed or inconclusive result is a valid result. Risk-forecast quality does not imply trading performance, and no performance claim is made in this protocol or in Phase 0.

## Universe, data and calendar

One instrument, spot XAUUSD (USD per troy ounce), from tick data of one candidate source (Dukascopy; see [data contract](data_contract.md)). Sessions follow the 24/5 rule in the [calendar decision](calendar_decision.md): 17:00 America/New_York cut, weekdays only, 260 sessions per year, no XNYS. Price is the bid/ask mid at the session close; observed spreads feed the cost model. A single instrument and a single quote source cannot establish generality. The source supplies no historical `available_at`, so point-in-time availability is **not proven**; the decision time of session `D` is assumed to be its close.

## Date bands

| Band | Interval | Use |
| --- | --- | --- |
| Development | first complete month with valid data through 2015-12-31 | fit, baseline hyperparameter selection |
| Validation | 2016-01-01 through 2021-10-31 | model choice, one specification per horizon and target |
| Embargo | 2021-11-01 through 2022-11-30 (13 calendar months) | no use in fit or selection |
| Final (untouched) | 2022-12-01 through the last complete session of the frozen snapshot | single evaluation after freeze |

The development start depends on real coverage and is fixed in Phase 1 from the coverage report, before any model run, without looking at returns. The 13-month embargo follows the quant-trading-engine rule; labels are additionally purged by maturity as in MRI-006. The final band is not inspected during selection. Opening it is recorded once by the experiment registry and cannot be repeated.

## Features and targets (separate modules)

Let `P_t` be the session-close mid and `r_t = ln(P_t / P_{t-1})`. All windows are complete; nothing is backfilled; transforms with parameters are fitted on training data only.

- **Features at close of session `t`:** `r_t`; 20-session realized volatility `sqrt(260/20 * sum_{i=0..19} r_{t-i}^2)` (annualized, uncentered); 20-session momentum `ln(P_t / P_{t-20})`; and, for HAR-RV, the session realized variance `RV_t` from fixed 5-minute mid returns inside the session (the 5-minute grid is frozen, not tuned).
- **Targets (computed only by the targets module, never imported by features):** for `h` in {5, 20}, forward daily variance `V_{t,h} = (1/h) * sum_{j=1..h} r_{t+j}^2` and annualized volatility `sigma_{t,h} = sqrt(260 * V_{t,h})`. The primary target uses close-to-close squared returns, consistent with MRI; an intraday RV-based target is a secondary, labelled analysis.
- **Event:** `Y_{t,h} = 1[sigma_{t,h} > q_{h,0.90}]`, with `q` the 90th percentile of fully matured training-window targets at the fit origin, frozen for the following prediction block (MRI-004 rule).

## Models

Baselines (frozen set): trailing 20-session historical variance; EWMA variance with decay grid `lambda in {0.90, 0.94, 0.97, 0.99}` selected on development; GARCH(1,1) with standardized Student-t innovations as the primary specification and Gaussian innovations as a registered ablation, estimated by maximum likelihood with convergence diagnostics (failures reported, never hidden); HAR-RV (daily, weekly 5-session mean, monthly 22-session mean of `RV`, estimated by OLS). The best conventional baseline per horizon is chosen on the validation band by mean QLIKE and frozen before the final band.

Candidate: Gaussian HMM with 2 to 4 states, inputs `r_t` and 20-session realized volatility, trained on past windows only. Forecasts use **filtered** state probabilities `P(S_t | y_{1:t})`; smoothed posteriors are never used. States are mapped across fits by an explicit risk ordering (state variance); instability is reported. Regime-conditioned variance and event probabilities use training-only estimates and a training-only calibration step.

Trading stage: a single TSMOM specification (sign of the 260-session log return, long or short), position scaled to an annualized volatility target of 10% using a volatility forecast available at the decision time, gross leverage capped at 1.0, rebalanced once per session at the decision time and executed at the next session's first available quote. The lookback, target and cap are fixed here and not tuned. Comparators: passive long-only with the same vol targeting, and unscaled buy-and-hold.

## Retraining

Expanding training window; monthly retraining at the first session of each calendar month (fixed before evaluation); daily forecast origins once complete features exist. At each origin only labels matured by the fit date are used. Labels whose interval `(t, t+h]` crosses a fit or band boundary are purged; training labels never end inside validation or final. Zero extra embargo inside a band; the 13-month embargo applies between validation and final.

## Metrics, uncertainty and calibration

Primary: mean **QLIKE** `log(vhat) + V / vhat` for variance and **Brier** score `(p - Y)^2` for event probability, paired against each baseline on identical origins, per horizon. Secondary: volatility MAE/RMSE, event log loss with prespecified clipping, ROC-AUC/PR-AUC when both classes exist, reliability tables, calibration slope/intercept, regime dwell times, transition stability. Trading stage: net Sharpe, net annualized return, maximum drawdown, turnover, cost by component.

Uncertainty: paired **moving-block bootstrap** over chronological forecast origins, block length at least 20 sessions (primary 20; sensitivity at 40 and 60), 10,000 repetitions, fixed seed in the config. Overlapping 5- and 20-session labels create serial dependence, so no IID tests. Binomial rates use Wilson intervals, with an effective sample of `n / overlap` for overlapping windows (quant-simulation-framework convention). The frozen primary comparisons are four: candidate versus the selected baseline for QLIKE and Brier at `h = 5` and `h = 20`, with Holm correction across the four. Validation-band results carry no significance claim.

## Cost model (stage 2 and any cost-adjusted statement)

Costs are charged per rebalance from the position change: **spread** (half the observed bid-ask spread at execution times a multiplier), **slippage** (additional adverse move in basis points), and **swap** (overnight financing per session held, long and short rates separate, charged for sessions held across the daily cut, with the triple-swap rollover convention taken from the broker schedule when one is chosen). Scenarios are `low`, `base`, `high` in `configs/costs.yaml`, with spread multipliers 1x, 2x, 3x of the observed spread. Slippage values and swap rates are **null placeholders in Phase 0**; they must be filled from a documented schedule before any stage-2 run, and the loader refuses null values at run time. Scenario values are assumptions for sensitivity analysis, not market estimates. Cost sensitivity reports results under all three scenarios and with an independent replay of fills.

## Attempts and registry rules

Every variant is registered **before** evaluation through the experiment registry (exclusive record creation, never overwritten), including failures. Budget: at most 12 model or configuration variants across development and validation, counting rejected ones. The final band is opened exactly once after the frozen config, code commit, source manifest, model choices, cost scenarios and attempt log are bound. Later changes are a new protocol version tested on future data only. Each run records code commit and dirty status, `uv.lock` hash, source manifest hashes, config, calendar rule version, Python/OS, seeds, split indices, model diagnostics, predictions and failures.

## Leakage controls

Features and targets live in separate modules; chronological order and unique sessions are asserted; windows must be complete; no backfill or forward fill; fitted transforms use training rows only; the HMM exposes filtered probabilities only; event thresholds use matured training targets; labels are purged at boundaries; the final band is sealed by the registry. Leakage tests run on synthetic fixtures before any research run (`tests/leakage/`). A hash proves byte identity, not causal or financial validity.

## Success criteria and limits

**Stage 1 success:** on the frozen final band, the regime candidate has lower paired QLIKE and/or Brier than the selected conventional baseline, with a dependence-aware 95% block-bootstrap interval excluding zero after Holm correction, stable calibration, and no leakage-audit failure. Otherwise the report states no demonstrated improvement.

**Stage 2 success** (secondary, reported separately): net Sharpe above the passive vol-targeted comparator on the final band with a paired block-bootstrap interval excluding zero under the `base` and `high` cost scenarios. A gain under `low` costs only is reported as not robust.

Limits: one instrument and one source; quote-based mid prices; unverified historical availability; structural breaks; model misspecification; multiple testing across horizons and models; cost parameters that are assumptions. Synthetic fixtures verify software behavior only and carry no market information.
