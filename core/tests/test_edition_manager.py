"""Tests for Core EditionManager (SQLite persistence, admin key auth, and Pro gating)."""

from pathlib import Path

from fastapi.testclient import TestClient

from parsa_core.app import create_app
from parsa_core.config import Settings
from parsa_core.edition_manager import EditionManager
from parsa_core.pack_api import Edition


def test_edition_manager_sqlite_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "test_editions.db"
    manager1 = EditionManager(db_path=db_file)
    assert manager1.get_edition("pack_vision_qa") == Edition.FREE
    assert manager1.check_access("pack_vision_qa", Edition.FREE) is True
    assert manager1.check_access("pack_vision_qa", Edition.PRO) is False

    manager1.set_edition("pack_vision_qa", Edition.PRO)

    manager2 = EditionManager(db_path=db_file)
    assert manager2.get_edition("pack_vision_qa") == Edition.PRO
    assert manager2.check_access("pack_vision_qa", Edition.PRO) is True


def test_edition_gating_requires_admin_key_and_unlocks_pro(tmp_path: Path) -> None:
    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "parsa.db"),
        admin_api_key="secret-test-key",
    )
    client = TestClient(create_app(cfg))
    admin_headers = {"X-Admin-Key": "secret-test-key"}

    # 1. Initially FREE -> Pro route blocked
    assert client.post("/api/v1/packs/pack_vision_qa/analyze-pro").status_code == 403

    # 2. Missing or wrong admin key is rejected with 401
    no_key = client.put("/api/v1/editions/pack_vision_qa", json={"edition": "pro"})
    assert no_key.status_code == 401

    wrong_key = client.put(
        "/api/v1/editions/pack_vision_qa",
        json={"edition": "pro"},
        headers={"X-Admin-Key": "wrong-key"},
    )
    assert wrong_key.status_code == 401

    # 3. Valid admin key upgrades to PRO -> Pro route unlocked
    upgrade = client.put(
        "/api/v1/editions/pack_vision_qa",
        json={"edition": "pro"},
        headers=admin_headers,
    )
    assert upgrade.status_code == 200
    assert upgrade.json()["edition"] == "pro"
    assert client.post("/api/v1/packs/pack_vision_qa/analyze-pro").status_code == 200

    # 4. Valid admin key downgrades back to FREE -> Pro route blocked again
    downgrade = client.put(
        "/api/v1/editions/pack_vision_qa",
        json={"edition": "free"},
        headers=admin_headers,
    )
    assert downgrade.status_code == 200
    assert client.post("/api/v1/packs/pack_vision_qa/analyze-pro").status_code == 403
