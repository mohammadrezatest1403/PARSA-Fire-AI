"""Shared VisionPipeline abstraction: preprocess -> inference -> postprocess."""

import time
from abc import ABC, abstractmethod
from typing import TypeVar

import numpy as np
from pydantic import BaseModel

from parsa_core.inference import InferenceEngine

OutputT = TypeVar("OutputT")


class PipelineResult[OutputT](BaseModel):
    """Standard wrapper returned by vision pipelines with timing metadata."""

    output: OutputT
    elapsed_ms: float


class VisionPipeline[OutputT](ABC):
    """Reusable base pipeline for vision capability packs."""

    def __init__(self, engine: InferenceEngine) -> None:
        self.engine = engine

    @abstractmethod
    def preprocess(self, image_bytes: bytes) -> dict[str, np.ndarray]:
        """Transform raw image bytes into model input tensors."""

    @abstractmethod
    def postprocess(self, raw_outputs: dict[str, np.ndarray]) -> OutputT:
        """Transform raw model outputs into structured domain results."""

    def run(self, image_bytes: bytes) -> PipelineResult[OutputT]:
        """Execute the full pipeline end-to-end and measure latency."""
        if not self.engine.is_loaded:
            self.engine.load()
        start = time.perf_counter()
        inputs = self.preprocess(image_bytes)
        raw_outputs = self.engine.predict(inputs)
        output = self.postprocess(raw_outputs)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return PipelineResult(output=output, elapsed_ms=elapsed_ms)
