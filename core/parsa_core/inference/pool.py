"""LRU multi-model inference engine pool for bounded memory execution."""

from collections import OrderedDict
from pathlib import Path

from parsa_core.inference.base import ONNXInferenceEngine


class InferenceEnginePool:
    """Manages multiple ONNXInferenceEngine instances with LRU eviction."""

    def __init__(self, max_loaded_models: int = 4) -> None:
        if max_loaded_models < 1:
            raise ValueError("max_loaded_models must be at least 1.")
        self.max_loaded_models = max_loaded_models
        self._pool: OrderedDict[str, ONNXInferenceEngine] = OrderedDict()

    def get_or_load(
        self,
        model_id: str,
        model_path: str | Path,
        prefer_gpu: bool = False,
    ) -> ONNXInferenceEngine:
        """Return a loaded ONNX engine for model_id, evicting oldest if capacity is reached."""
        if model_id in self._pool:
            engine = self._pool.pop(model_id)
            if not engine.is_loaded:
                engine.load()
            self._pool[model_id] = engine
            return engine

        while len(self._pool) >= self.max_loaded_models:
            self._pool.popitem(last=False)

        engine = ONNXInferenceEngine(model_path=model_path, prefer_gpu=prefer_gpu)
        engine.load()
        self._pool[model_id] = engine
        return engine

    def unload(self, model_id: str) -> bool:
        """Unload a specific model from memory if present."""
        return self._pool.pop(model_id, None) is not None

    def unload_all(self) -> None:
        """Clear all loaded models from memory."""
        self._pool.clear()

    def loaded_model_ids(self) -> list[str]:
        """Return list of currently loaded model IDs in LRU order."""
        return list(self._pool.keys())
