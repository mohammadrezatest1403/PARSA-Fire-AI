"""Model registry, local caching, and SHA-256 verification."""

import hashlib
from pathlib import Path

from pydantic import BaseModel


class ModelSpec(BaseModel):
    """Specification of a model required by core or a capability pack."""

    model_id: str
    filename: str
    pack_id: str = "core"
    version: str = "1.0.0"
    task_family: str = "general"
    tier: str = "free"
    input_size: tuple[int, int] = (640, 640)
    class_names: list[str] | None = None
    description_fa: str = ""
    sha256: str | None = None
    url: str | None = None


class ModelStatus(BaseModel):
    """Current local availability and integrity status of a registered model."""

    spec: ModelSpec
    local_path: str
    installed: bool
    verified: bool


def compute_sha256(file_path: Path) -> str:
    """Compute SHA-256 hex digest of a file in chunks."""
    hasher = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


class ModelManager:
    """Manages model registration, local paths, and hash verification."""

    def __init__(self, models_dir: str | Path = "models") -> None:
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self._registry: dict[str, ModelSpec] = {}

    def register(self, spec: ModelSpec) -> None:
        """Register a model specification in the manager."""
        self._registry[spec.model_id] = spec

    def get_spec(self, model_id: str) -> ModelSpec:
        """Return the registered specification for a model_id."""
        if model_id not in self._registry:
            raise KeyError(f"Model '{model_id}' is not registered.")
        return self._registry[model_id]

    def get_model_path(self, model_id: str) -> Path:
        """Return the expected local path for a registered model."""
        spec = self.get_spec(model_id)
        return self.models_dir / spec.pack_id / spec.filename

    def get_status(self, model_id: str) -> ModelStatus:
        """Check whether a registered model is installed and passes hash verification."""
        spec = self.get_spec(model_id)
        path = self.get_model_path(model_id)
        installed = path.is_file()

        if not installed:
            verified = False
        elif spec.sha256 is None:
            verified = True
        else:
            verified = compute_sha256(path).lower() == spec.sha256.lower()

        return ModelStatus(
            spec=spec,
            local_path=str(path),
            installed=installed,
            verified=verified,
        )

    def list_models(self) -> list[ModelStatus]:
        """List all registered models and their current status."""
        return [self.get_status(model_id) for model_id in self._registry]

    def list_models_by_pack(self, pack_id: str) -> list[ModelStatus]:
        """List registered models belonging to a specific capability pack."""
        return [
            self.get_status(model_id)
            for model_id, spec in self._registry.items()
            if spec.pack_id == pack_id
        ]
