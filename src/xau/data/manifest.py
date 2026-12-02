"""Content-addressed manifest: SHA-256 per file, exclusive writes, verified reload."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


class ManifestError(ValueError):
    """A manifest is malformed, conflicts with an existing one, or fails verification."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def build_manifest(base_dir: Path, files: list[Path], metadata: dict[str, Any]) -> dict[str, Any]:
    """Hash ``files`` (relative to ``base_dir``) and combine with caller-supplied metadata."""
    hashes = {str(f): sha256_file(base_dir / f) for f in sorted(files)}
    body = {"metadata": metadata, "files": hashes}
    return {**body, "manifest_sha256": hashlib.sha256(canonical_json(body)).hexdigest()}


def write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    """Write exclusively; an existing path is never overwritten."""
    try:
        with path.open("x", encoding="utf-8") as handle:
            json.dump(manifest, handle, sort_keys=True, indent=2)
    except FileExistsError as exc:
        raise ManifestError(f"{path} already exists; manifests are immutable") from exc


def verify_manifest(path: Path, base_dir: Path) -> dict[str, Any]:
    """Reload a manifest and recompute every hash; any mismatch is an error."""
    manifest: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    body = {"metadata": manifest["metadata"], "files": manifest["files"]}
    if hashlib.sha256(canonical_json(body)).hexdigest() != manifest["manifest_sha256"]:
        raise ManifestError("manifest hash mismatch")
    for rel, expected in manifest["files"].items():
        target = base_dir / rel
        if not target.exists():
            raise ManifestError(f"missing file {rel}")
        if sha256_file(target) != expected:
            raise ManifestError(f"hash mismatch for {rel}")
    return manifest
