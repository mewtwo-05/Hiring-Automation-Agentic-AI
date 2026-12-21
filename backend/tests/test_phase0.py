"""Offline Phase 0 unit tests (no live API keys or DB server required)."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.llm import _is_configured, get_llm
from app.main import app


def test_database_url_password_is_masked() -> None:
    s = Settings(database_url="postgresql://hiring_user:secret123@localhost:5432/hiring_automation")
    masked = s.masked_database_url()
    assert "secret123" not in masked
    assert "hiring_user:***@localhost:5432/hiring_automation" in masked


def test_placeholder_keys_rejected() -> None:
    assert _is_configured("") is False
    assert _is_configured("your_google_ai_studio_key_here") is False
    assert _is_configured("gsk_real_looking_token") is True


def test_missing_key_raises_clear_error(monkeypatch) -> None:
    from app import config

    config.get_settings.cache_clear()
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    try:
        try:
            get_llm(provider="gemini")
            assert False, "Expected ValueError for missing GOOGLE_API_KEY"
        except ValueError as exc:
            assert "GOOGLE_API_KEY" in str(exc)
    finally:
        config.get_settings.cache_clear()


def test_health_and_llm_status_endpoints() -> None:
    client = TestClient(app)
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["phase"].startswith("phase-")

    llm = client.get("/llm/status")
    assert llm.status_code == 200
    llm_body = llm.json()
    assert "providers" in llm_body
    assert "gemini" in llm_body["providers"]
    assert "groq" in llm_body["providers"]
