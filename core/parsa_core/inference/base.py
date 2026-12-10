"""Base inference interfaces and ONNX Runtime wrapper."""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort


def select_onnx_providers(prefer_gpu: bool = False) -> list[str]:
    """Select available ONNX Runtime execution providers (CPU always included as fallback)."""
    available = ort.get_available_providers()
    providers: list[str] = []
    if prefer_gpu and "CUDAExecutionProvider" in available:
        providers.append("CUDAExecutionProvider")
    if "CPUExecutionProvider" in available:
        providers.append("CPUExecutionProvider")
    return providers or available


class InferenceEngine(ABC):
    """Abstract base class for all inference engines in PARSA Core."""

    @abstractmethod
    def load(self) -> None:
        """Load the model into memory."""

    @abstractmethod
    def predict(self, inputs: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
        """Run inference on preprocessed numpy tensors."""

    @property
    @abstractmethod
    def is_loaded(self) -> bool:
        """Return whether the model is currently loaded."""


class ONNXInferenceEngine(InferenceEngine):
    """ONNX Runtime wrapper supporting CPU-first execution with optional GPU."""

    def __init__(self, model_path: str | Path, prefer_gpu: bool = False) -> None:
        self.model_path = Path(model_path)
        self.prefer_gpu = prefer_gpu
        self._session: Any | None = None

    @property
    def is_loaded(self) -> bool:
        return self._session is not None

    def load(self) -> None:
        if not self.model_path.is_file():
            raise FileNotFoundError(f"ONNX model not found: {self.model_path}")
        providers = select_onnx_providers(prefer_gpu=self.prefer_gpu)
        self._session = ort.InferenceSession(str(self.model_path), providers=providers)

    def predict(self, inputs: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
        if self._session is None:
            raise RuntimeError("Model is not loaded. Call load() before predict().")
        output_names = [out.name for out in self._session.get_outputs()]
        raw_outputs = self._session.run(output_names, inputs)
        return {
            name: np.asarray(arr)
            for name, arr in zip(output_names, raw_outputs, strict=True)
        }
