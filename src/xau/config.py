"""Typed loaders for the frozen protocol and cost configs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from xau.evaluation.walk_forward import Bands


class ConfigError(ValueError):
    """A config file is malformed or incomplete."""


@dataclass(frozen=True)
class Protocol:
    protocol_id: str
    seed: int
    horizons: tuple[int, ...]
    event_quantile: float
    attempt_budget: int
    sessions_per_year: int
    bands: Bands
    bootstrap_block: int
    bootstrap_repetitions: int
    raw: dict[str, Any]


def _read(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: expected a mapping")
    return data


def load_protocol(path: Path) -> Protocol:
    raw = _read(path)
    try:
        b = raw["bands"]
        bands = Bands(
            development_end=date.fromisoformat(b["development_end"]),
            validation_end=date.fromisoformat(b["validation_end"]),
            final_start=date.fromisoformat(b["final_start"]),
            embargo_months=int(b["embargo_months"]),
        )
        return Protocol(
            protocol_id=str(raw["protocol_id"]),
            seed=int(raw["seed"]),
            horizons=tuple(int(h) for h in raw["horizons"]),
            event_quantile=float(raw["event_quantile"]),
            attempt_budget=int(raw["attempt_budget"]),
            sessions_per_year=int(raw["calendar"]["sessions_per_year"]),
            bands=bands,
            bootstrap_block=int(raw["bootstrap"]["block_length"]),
            bootstrap_repetitions=int(raw["bootstrap"]["repetitions"]),
            raw=raw,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ConfigError(f"{path}: invalid protocol config: {exc}") from exc


def load_costs(path: Path, *, require_complete: bool) -> dict[str, dict[str, float | None]]:
    """Load cost scenarios; with ``require_complete`` any null value is an error."""
    scenarios = _read(path).get("scenarios")
    if not isinstance(scenarios, dict) or set(scenarios) != {"low", "base", "high"}:
        raise ConfigError(f"{path}: scenarios must be exactly low, base, high")
    out: dict[str, dict[str, float | None]] = {}
    for name, params in scenarios.items():
        out[name] = {k: (None if v is None else float(v)) for k, v in params.items()}
        if require_complete:
            missing = sorted(k for k, v in out[name].items() if v is None)
            if missing:
                raise ConfigError(f"scenario {name}: null cost parameters {missing}")
    return out
