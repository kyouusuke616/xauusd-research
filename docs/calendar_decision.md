# XAUUSD session calendar decision (XAU-001)

Status: **approved by the project owner before Phase 0 implementation; frozen with the research protocol.** This is a design decision, not an empirical result. No market data was inspected.

## Why not XNYS

Spot gold (XAUUSD) is an over-the-counter market that trades continuously from Sunday evening to Friday evening (24/5). US equity exchange sessions (XNYS) would drop overnight Asian and European gold trading, discard Sunday-evening quotes and impose US equity holidays that do not stop gold. The MRI projects use `exchange-calendars` XNYS; XAU-001 deliberately does **not**, and has no calendar library dependency. Daily sessions are defined by the rule below.

## Options considered

| Option | Daily cut | Pros | Cons |
| --- | --- | --- | --- |
| **A (chosen)** | 17:00 America/New_York | Market convention for FX and metals; Sunday-evening reopening belongs to Monday's bar; weekend is exactly the Friday-close to Sunday-reopen interval | Cut moves in UTC with US daylight saving (22:00 UTC in winter, 21:00 UTC in summer); needs DST boundary tests |
| B | 22:00 UTC fixed | No DST logic | In US summer the cut falls at 18:00 New York, off the market convention; Friday bar closes an hour after the market's usual close |
| C | 00:00 UTC | Simple civil-day bars | Splits the London/New York overlap across two bars |

## Rules (Option A)

1. **Session definition.** A session labelled with calendar date `D` (New York local date) covers the half-open interval `(close(D-1 weekday), close(D)]` in UTC, where `close(D)` is 17:00 America/New_York on `D`, converted with the IANA `America/New_York` zone. A tick at exactly 17:00 belongs to the session that closes at that instant.
2. **Session dates.** Weekdays (Monday to Friday) only. The interval before Monday's close starts at Friday's close, so Sunday-evening ticks belong to Monday. Saturday and Sunday are never session dates. Ticks inside the weekend closure (Friday 17:00 exclusive to Sunday 17:00 New York) are a validation warning, because they are expected to be absent or stale.
3. **Decision time.** The decision time of the session `D` is `close(D)`. A feature computed from session `D` is first usable after that instant. The source supplies no `available_at`, so this is an assumption (see the data contract).
4. **Bar price.** The session close price is the mid `(bid + ask) / 2` of the last tick with timestamp `<= close(D)` inside the session. If that tick is older than the staleness limit in `configs/protocol.yaml` (`max_close_staleness_minutes`), the session is marked `stale_close` and excluded as a return endpoint; it is never forward-filled.
5. **Returns.** Log return between consecutive session closes. A return needs both endpoints valid; a missing or excluded endpoint makes the return missing, never zero. Sessions after a missing session do not bridge the gap: the next return after a gap is also missing unless explicitly tolerated by a pre-registered rule (none is tolerated in XAU-001).
6. **Holidays.** No holiday list. 25 December and 1 January are ordinary weekday sessions if ticks exist, because the source quotes may be thin but present. A session whose tick count is below `min_ticks_per_session` in the config is marked `low_liquidity` and excluded from scoring by a rule fixed before evaluation. Exclusions are counted and reported, not silently dropped.
7. **Gaps.** An intra-session gap between consecutive ticks longer than `max_tick_gap_minutes` is flagged and reported with the session date. Flags never trigger fills or interpolation. Whether flagged sessions are excluded is decided by the frozen config, not by looking at outcomes.
8. **Expected session set.** All weekdays in the requested range. Missing weekdays are validation errors unless listed in a frozen, version-controlled exceptions file with a reason (for example a documented source outage). The file is created in Phase 1 from the validation report, before any model is run.
9. **Annualization.** 260 sessions per year (52 weeks x 5 weekdays), frozen. The MRI value of 252 is calibrated to XNYS and does not apply.

## Tests that enforce this decision

`tests/unit/test_calendar.py` covers the 17:00 cut in winter and summer, both US daylight-saving transitions, the Sunday-evening reopening, boundary ticks at exactly 17:00 and weekend rejection. `tests/leakage/test_boundaries.py` checks that a tick after the cut never changes a past session.

## Residual risks

- Real quotes may show activity inside the weekend closure or around the cut; Phase 1 validation reports it and the rules above do not change after seeing returns.
- Quoted mid prices are not exchange trades; the source has no auditable volume.
- Daylight-saving dates differ between the United States and other regions; only the New York rule governs.
