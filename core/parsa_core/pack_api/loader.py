"""Dynamic discovery and loading of capability packs."""

import importlib.util
import sys
from pathlib import Path

from fastapi import FastAPI

from parsa_core.model_manager import ModelManager
from parsa_core.pack_api.contract import (
    Edition,
    EditionGateFn,
    PackInterface,
    PackMetadata,
)


def _default_edition_gate(pack_id: str, required_edition: Edition) -> bool:
    """Default core gate until Phase 6 (EditionManager): allows FREE, blocks PRO."""
    return required_edition == Edition.FREE


class PackLoader:
    """Discovers, validates, registers, and mounts capability packs."""

    def __init__(
        self,
        packs_dir: str | Path = "products",
        model_manager: ModelManager | None = None,
        edition_gate: EditionGateFn | None = None,
    ) -> None:
        self.packs_dir = Path(packs_dir)
        self.model_manager = model_manager
        self.edition_gate = edition_gate or _default_edition_gate
        self._packs: dict[str, PackInterface] = {}

    def register_pack(self, pack: PackInterface) -> None:
        """Validate and register a pack instance and its required models."""
        if not isinstance(pack, PackInterface):
            raise TypeError("Pack must implement PackInterface.")
        if not pack.pack_id:
            raise ValueError("Pack must define a non-empty pack_id.")
        if pack.pack_id in self._packs:
            raise ValueError(f"Duplicate pack_id detected: '{pack.pack_id}'.")

        self._packs[pack.pack_id] = pack
        if self.model_manager is not None:
            for spec in pack.model_requirements:
                self.model_manager.register(spec)

    def discover_packs(self) -> list[PackInterface]:
        base_dir = (
            getattr(self, "products_dir", None)
            or getattr(self, "_products_dir", Path("products"))
        )
        resolved_dir = Path(base_dir) if base_dir is not None else Path("products")
        repo_root = str(resolved_dir.resolve().parent)
        if repo_root not in sys.path:
            sys.path.insert(0, repo_root)
        """Scan packs_dir for subdirectories containing pack.py with create_pack()."""
        discovered: list[PackInterface] = []
        if not self.packs_dir.is_dir():
            return discovered

        for entry in sorted(self.packs_dir.iterdir()):
            pack_file = entry / "pack.py"
            if not (entry.is_dir() and pack_file.is_file()):
                continue

            module_name = f"parsa_pack_{entry.name}"
            spec = importlib.util.spec_from_file_location(module_name, pack_file)
            if spec is None or spec.loader is None:
                continue

            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)

            factory = getattr(module, "create_pack", None)
            if not callable(factory):
                raise ValueError(f"Pack file '{pack_file}' must define create_pack().")

            pack = factory()
            self.register_pack(pack)
            discovered.append(pack)

        return discovered

    def mount_packs(self, app: FastAPI) -> None:
        """Mount all registered packs' FastAPI routers onto the core application."""
        for pack in self._packs.values():
            router = pack.create_router(self.edition_gate)
            app.include_router(
                router,
                prefix=f"/api/v1/packs/{pack.pack_id}",
                tags=[f"pack:{pack.pack_id}"],
            )

    def list_metadata(self) -> list[PackMetadata]:
        """Return metadata for all loaded packs."""
        return [pack.get_metadata() for pack in self._packs.values()]

    def get_pack(self, pack_id: str) -> PackInterface | None:
        """Retrieve a loaded pack by its unique pack_id."""
        return self._packs.get(pack_id)
