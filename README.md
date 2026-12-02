# XAUUSD research (XAU-001)

Reproducible research on XAUUSD risk forecasting (EWMA, GARCH(1,1), HAR-RV and a Gaussian HMM with
filtered probabilities) and, as a secondary stage, a volatility-targeted TSMOM net of costs.
A negative result is a valid result. **Phase 0: protocol, contracts and software skeleton only. No real
data has been downloaded and no model has been trained; no performance claim is made.**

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
