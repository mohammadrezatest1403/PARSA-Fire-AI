"""Tests for core server health, info, network discovery, and static MIME types."""

from pathlib import Path

from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.config import Settings, settings


def test_health_endpoint() -> None:
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == settings.app_name
    assert data["version"] == settings.version


def test_platform_info_and_network_endpoints() -> None:
    client = TestClient(create_app())
    info = client.get("/api/v1/info").json()
    assert info["name"] == settings.app_name
    assert info["loaded_packs"] == ["pack_fire_smoke"]

    net = client.get("/api/v1/system/network").json()
    assert net["local_url"] == f"http://127.0.0.1:{settings.port}"
    assert isinstance(net["mobile_urls"], list)


def test_static_js_mime_type_and_favicon(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>OK</body></html>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")

    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "parsa.db"),
        web_dist_dir=str(dist_dir),
    )
    client = TestClient(create_app(cfg))

    js_resp = client.get("/assets/app.js")
    assert js_resp.status_code == 200
    assert "application/javascript" in js_resp.headers["content-type"]

    fav_resp = client.get("/favicon.ico")
    assert fav_resp.status_code in {200, 204}


def test_cors_allows_local_vite_and_rejects_untrusted_origins() -> None:
    client = TestClient(create_app())
    allowed = client.options(
        "/health",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    assert "access-control-allow-credentials" not in allowed.headers

    rejected = client.options(
        "/health",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert rejected.status_code == 400
    assert "access-control-allow-origin" not in rejected.headers
