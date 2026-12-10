"""Tests for base inference engine, OpenCV preprocessing, and VisionPipeline."""

import cv2
import numpy as np
import pytest
from parsa_core.inference import InferenceEngine, select_onnx_providers
from parsa_core.pipeline import (
    VisionPipeline,
    decode_image_bytes,
    preprocess_to_nchw,
)


class _DummyEngine(InferenceEngine):
    def __init__(self) -> None:
        self._loaded = False

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def load(self) -> None:
        self._loaded = True

    def predict(self, inputs: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
        tensor = inputs["image"]
        return {"mean_intensity": np.array([float(tensor.mean())], dtype=np.float32)}


class _DummyVisionPipeline(VisionPipeline[dict[str, float]]):
    def preprocess(self, image_bytes: bytes) -> dict[str, np.ndarray]:
        img = decode_image_bytes(image_bytes)
        tensor = preprocess_to_nchw(img, target_size=(64, 64))
        return {"image": tensor}

    def postprocess(self, raw_outputs: dict[str, np.ndarray]) -> dict[str, float]:
        return {"score": round(float(raw_outputs["mean_intensity"][0]), 4)}


def _make_sample_png_bytes() -> bytes:
    img = np.full((32, 48, 3), 128, dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", img)
    assert ok
    return encoded.tobytes()


def test_onnx_providers_include_cpu() -> None:
    providers = select_onnx_providers(prefer_gpu=False)
    assert "CPUExecutionProvider" in providers


def test_decode_and_preprocess_image() -> None:
    png_bytes = _make_sample_png_bytes()
    img = decode_image_bytes(png_bytes)
    assert img.shape == (32, 48, 3)

    tensor = preprocess_to_nchw(img, target_size=(64, 64))
    assert tensor.shape == (1, 3, 64, 64)
    assert tensor.dtype == np.float32
    assert 0.0 <= float(tensor.min()) <= float(tensor.max()) <= 1.0


def test_decode_invalid_image_raises() -> None:
    with pytest.raises(ValueError):
        decode_image_bytes(b"not-an-image")


def test_vision_pipeline_end_to_end() -> None:
    engine = _DummyEngine()
    pipeline = _DummyVisionPipeline(engine)
    result = pipeline.run(_make_sample_png_bytes())

    assert engine.is_loaded is True
    assert result.elapsed_ms >= 0.0
    assert 0.45 <= result.output["score"] <= 0.55
