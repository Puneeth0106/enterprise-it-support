import sqlite3

from fastapi.testclient import TestClient


def test_health_and_ui_start_without_provider_credentials(tmp_path, monkeypatch):
    for name in ("OPENAI_API_KEY", "PINECONE_API_KEY", "TAVILY_API_KEY"):
        monkeypatch.setenv(name, "")
    audit_db = tmp_path / "new" / "audit.db"
    monkeypatch.setenv("AUDIT_DB_PATH", str(audit_db))

    from app.core.config import get_settings
    from app.services import audit

    monkeypatch.setattr(audit.settings, "audit_db_path", str(audit_db))
    monkeypatch.setattr(get_settings(), "app_name", "Offline IT Support")
    from app.main import app

    with TestClient(app) as client:
        assert client.get("/api/health").json() == {
            "status": "ok",
            "service": "Offline IT Support",
        }
        assert "Offline IT Support" in client.get("/").text
        assert client.get("/static/css/style.css").status_code == 200

    with sqlite3.connect(audit_db) as db:
        assert db.execute("SELECT count(*) FROM query_audit").fetchone() == (0,)
