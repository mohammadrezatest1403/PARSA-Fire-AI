"""Formal Pack Contract that every capability pack must implement."""

from abc import ABC, abstractmethod
from collections.abc import Callable
from enum import StrEnum

from fastapi import APIRouter
from pydantic import BaseModel

from parsa_core.model_manager import ModelSpec


class TaskType(StrEnum):
    """Supported AI task categories for capability packs."""

    DETECTION = "detection"
    CLASSIFICATION = "classification"
    OCR = "ocr"
    QA = "qa"
    CUSTOM = "custom"


class Edition(StrEnum):
    """Supported product tiers for capability packs."""

    FREE = "free"
    PRO = "pro"


class PackMetadata(BaseModel):
    """Serializable summary of a loaded capability pack."""

    pack_id: str
    name: str
    version: str
    task_type: TaskType
    supported_editions: list[Edition]
    route_prefix: str
    model_ids: list[str]


# Signature for edition gating callback enforced by Core's edition_manager
EditionGateFn = Callable[[str, Edition], bool]


class PackInterface(ABC):
    """Abstract contract every PARSA AI capability pack must implement."""

    pack_id: str
    name: str
    version: str
    task_type: TaskType
    supported_editions: list[Edition]
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    model_requirements: list[ModelSpec]

    @abstractmethod
    def create_router(self, free_vs_pro_gate: EditionGateFn) -> APIRouter:
        """Build and return the FastAPI router for this pack."""

    def get_metadata(self) -> PackMetadata:
        """Return serializable metadata describing this pack."""
        return PackMetadata(
            pack_id=self.pack_id,
            name=self.name,
            version=self.version,
            task_type=self.task_type,
            supported_editions=list(self.supported_editions),
            route_prefix=f"/api/v1/packs/{self.pack_id}",
            model_ids=[spec.model_id for spec in self.model_requirements],
        )
