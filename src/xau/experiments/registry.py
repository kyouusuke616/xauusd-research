"""Attempt registry. Records are created exclusively and never overwritten."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SELECTION_PHASES = ("development", "validation")


class RegistryError(RuntimeError):
    """A registry rule (exclusivity, budget, sealed final band) was violated."""


@dataclass(frozen=True)
class AttemptRegistry:
    root: Path
    budget: int = 12

    def _write_exclusive(self, path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8") as handle:
                json.dump(payload, handle, sort_keys=True, indent=2)
        except FileExistsError as exc:
            raise RegistryError(f"{path} already exists; records are immutable") from exc

    def attempts(self) -> list[Path]:
        return sorted((self.root / "attempts").glob("*.json"))

    def register_attempt(self, attempt_id: str, phase: str, spec: dict[str, Any]) -> Path:
        """Register a variant BEFORE evaluating it; rejected and failed variants count too."""
        if phase not in SELECTION_PHASES:
            raise RegistryError("attempts are allowed only in development or validation")
        if len(self.attempts()) >= self.budget:
            raise RegistryError(f"attempt budget of {self.budget} exhausted")
        path = self.root / "attempts" / f"{attempt_id}.json"
        self._write_exclusive(path, {"attempt_id": attempt_id, "phase": phase, "spec": spec})
        return path

    @property
    def final_opened(self) -> bool:
        return (self.root / "final_opened.json").exists()

    def open_final(self, binding: dict[str, str]) -> Path:
        """Open the final band exactly once, bound to frozen config/code/source/attempt hashes."""
        required = {"config_sha256", "code_commit", "source_manifest_sha256", "attempt_log_sha256"}
        if missing := required - binding.keys():
            raise RegistryError(f"missing bindings: {sorted(missing)}")
        return self._write_final(binding)

    def _write_final(self, binding: dict[str, str]) -> Path:
        path = self.root / "final_opened.json"
        self._write_exclusive(path, {"binding": binding})
        return path

    def require_final_sealed(self) -> None:
        """Call from selection code: raises if the final band was already opened."""
        if self.final_opened:
            raise RegistryError("final band already opened; selection is closed")
