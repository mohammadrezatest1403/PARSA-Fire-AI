"""Tests for scripts.download_models utility."""

from pathlib import Path

from parsa_core.model_manager import compute_sha256

from scripts.download_models import ensure_yolov8n_model


def test_ensure_yolov8n_model_from_local_file_url(tmp_path: Path) -> None:
    source_file = tmp_path / "source_yolov8n.onnx"
    source_file.write_bytes(b"fake-onnx-binary-content")
    expected_digest = compute_sha256(source_file)

    target_models_dir = tmp_path / "models"
    status = ensure_yolov8n_model(
        models_dir=target_models_dir,
        urls=[source_file.as_uri()],
        expected_sha256=expected_digest,
    )

    assert status.installed is True
    assert status.verified is True
    assert Path(status.local_path).is_file()
