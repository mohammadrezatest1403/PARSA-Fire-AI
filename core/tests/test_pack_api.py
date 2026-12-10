"""Tests for Pack Contract, dynamic discovery, and router mounting."""

from pathlib import Path

from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.config import Settings

MOCK_PACK_CODE = """
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from parsa_core.model_manager import ModelSpec
from parsa_core.pack_api import Edition, EditionGateFn, PackInterface, TaskType


class EchoInput(BaseModel):
    text: str


class EchoOutput(BaseModel):
    echo: str


class MockEchoPack(PackInterface):
    pack_id = "pack_mock_echo"
    name = "Mock Echo Pack"
    version = "0.1.0"
    task_type = TaskType.CUSTOM
    supported_editions = [Edition.FREE, Edition.PRO]
    input_schema = EchoInput
    output_schema = EchoOutput
    model_requirements = [
        ModelSpec(
            model_id="mock-echo-model",
            filename="mock.onnx",
            pack_id="pack_mock_echo",
        )
    ]

    def create_router(self, free_vs_pro_gate: EditionGateFn) -> APIRouter:
        router = APIRouter()

        @router.post("/echo", response_model=EchoOutput)
        async def echo_free(payload: EchoInput) -> EchoOutput:
            return EchoOutput(echo=payload.text)

        @router.get("/pro-only")
        async def pro_only() -> dict[str, str]:
            if not free_vs_pro_gate(self.pack_id, Edition.PRO):
                raise HTTPException(status_code=403, detail="Pro edition required")
            return {"status": "pro_access_granted"}

        return router


def create_pack() -> PackInterface:
    return MockEchoPack()
"""


def test_dynamic_pack_discovery_and_mounting(tmp_path: Path) -> None:
    packs_dir = tmp_path / "products"
    pack_folder = packs_dir / "pack_mock_echo"
    pack_folder.mkdir(parents=True)
    (pack_folder / "pack.py").write_text(MOCK_PACK_CODE, encoding="utf-8")

    cfg = Settings(models_dir=str(tmp_path / "models"), packs_dir=str(packs_dir))
    client = TestClient(create_app(cfg))

    # 1. Pack appears in /api/v1/info and /api/v1/packs
    info_resp = client.get("/api/v1/info")
    assert info_resp.status_code == 200
    assert "pack_mock_echo" in info_resp.json()["loaded_packs"]

    packs_resp = client.get("/api/v1/packs")
    assert packs_resp.status_code == 200
    packs_data = packs_resp.json()
    assert len(packs_data) == 1
    assert packs_data[0]["pack_id"] == "pack_mock_echo"

    # 2. Pack's model requirement was auto-registered in ModelManager
    models_resp = client.get("/api/v1/system/models")
    assert models_resp.status_code == 200
    assert any(m["spec"]["model_id"] == "mock-echo-model" for m in models_resp.json())

    # 3. Free route works
    echo_resp = client.post("/api/v1/packs/pack_mock_echo/echo", json={"text": "سلام پارسا"})
    assert echo_resp.status_code == 200
    assert echo_resp.json() == {"echo": "سلام پارسا"}

    # 4. Pro route is blocked by Core's edition gate
    pro_resp = client.get("/api/v1/packs/pack_mock_echo/pro-only")
    assert pro_resp.status_code == 403
