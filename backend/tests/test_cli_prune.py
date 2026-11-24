"""`download-models --prune` keeps exactly the ONNX files the analyzer loaded."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from app.cli import _prune_face_models


def _touch(path: Path, size: int = 16) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"0" * size)
    return path


def test_prune_keeps_loaded_models_and_removes_the_rest(tmp_path: Path) -> None:
    root = tmp_path / "models"
    det = _touch(root / "pack" / "det.onnx")
    rec = _touch(root / "pack" / "rec.onnx")
    unused = _touch(root / "pack" / "landmarks.onnx")
    archive = _touch(root / "pack.zip")
    app = SimpleNamespace(
        models={
            "detection": SimpleNamespace(model_file=str(det)),
            "recognition": SimpleNamespace(model_file=str(rec)),
        }
    )

    _prune_face_models(root, "pack", app)

    assert det.exists() and rec.exists()
    assert not unused.exists()
    assert not archive.exists()


def test_prune_is_skipped_when_loaded_models_are_unknown(tmp_path: Path) -> None:
    root = tmp_path / "models"
    model = _touch(root / "pack" / "det.onnx")
    archive = _touch(root / "pack.zip")

    _prune_face_models(root, "pack", SimpleNamespace(models={}))

    assert model.exists() and archive.exists()
