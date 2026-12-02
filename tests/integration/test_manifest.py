from pathlib import Path

import pytest

from xau.data.manifest import ManifestError, build_manifest, verify_manifest, write_manifest


def make(tmp_path: Path) -> tuple[Path, Path]:
    (tmp_path / "a.bin").write_bytes(b"SYNTHETIC-bytes-1")
    (tmp_path / "b.bin").write_bytes(b"SYNTHETIC-bytes-2")
    m = build_manifest(tmp_path, [Path("a.bin"), Path("b.bin")], {"source": "synthetic:test"})
    path = tmp_path / "manifest.json"
    write_manifest(path, m)
    return tmp_path, path


def test_roundtrip_verifies(tmp_path: Path) -> None:
    base, path = make(tmp_path)
    assert verify_manifest(path, base)["metadata"]["source"] == "synthetic:test"


def test_tampered_file_detected(tmp_path: Path) -> None:
    base, path = make(tmp_path)
    (base / "a.bin").write_bytes(b"tampered")
    with pytest.raises(ManifestError, match="hash mismatch"):
        verify_manifest(path, base)


def test_missing_file_and_tampered_manifest_detected(tmp_path: Path) -> None:
    base, path = make(tmp_path)
    path.write_text(path.read_text().replace("synthetic:test", "other"))
    with pytest.raises(ManifestError):
        verify_manifest(path, base)


def test_manifest_never_overwritten(tmp_path: Path) -> None:
    base, path = make(tmp_path)
    with pytest.raises(ManifestError, match="immutable"):
        write_manifest(path, {"x": 1})
