from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.frontend import mount_frontend


def _build_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>GoldAI</body></html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('goldai')", encoding="utf-8")
    return dist


def test_mount_frontend_serves_spa_assets_and_api_404(tmp_path):
    app = FastAPI()

    assert mount_frontend(app, _build_dist(tmp_path)) is True

    client = TestClient(app)
    assert "GoldAI" in client.get("/").text
    assert "GoldAI" in client.get("/market-analysis").text
    assert client.get("/assets/app.js").text == "console.log('goldai')"
    assert client.get("/api/v1/does-not-exist").status_code == 404


def test_mount_frontend_skips_when_build_is_missing(tmp_path):
    app = FastAPI()

    assert mount_frontend(app, tmp_path / "missing") is False
