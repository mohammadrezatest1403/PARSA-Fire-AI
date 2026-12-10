"""Tests for InferenceEnginePool and Multi-YOLO pack model listing & gating."""

from pathlib import Path

from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.inference import InferenceEnginePool, ONNXInferenceEngine


def test_inference_engine_pool_lru_eviction(monkeypatch: object, tmp_path: Path) -> None:
    loaded_calls: list[str] = []

    def fake_load(self: ONNXInferenceEngine) -> None:
        loaded_calls.append(self.model_path.name)
        self._session = "fake-session"

    monkeypatch.setattr(ONNXInferenceEngine, "load", fake_load)  # type: ignore[attr-defined]

    pool = InferenceEnginePool(max_loaded_models=2)
    pool.get_or_load("m1", tmp_path / "m1.onnx")
    pool.get_or_load("m2", tmp_path / "m2.onnx")
    assert pool.loaded_model_ids() == ["m1", "m2"]

    # Touch m1 so m2 becomes least-recently-used
    pool.get_or_load("m1", tmp_path / "m1.onnx")
    assert pool.loaded_model_ids() == ["m2", "m1"]

    # Loading m3 evicts m2
    pool.get_or_load("m3", tmp_path / "m3.onnx")
    assert pool.loaded_model_ids() == ["m1", "m3"]


def test_vision_qa_lists_multiple_yolo_models() -> None:
    client = TestClient(create_app())
    resp = client.get("/api/v1/packs/pack_vision_qa/models")
    assert resp.status_code == 200
    models = resp.json()
    model_ids = {m["model_id"] for m in models}
    assert {"yolov8n-detector", "yolo11n-detector", "yolov8s-detector", "yolo11s-detector"} <= model_ids
