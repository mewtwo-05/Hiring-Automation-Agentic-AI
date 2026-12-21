"""FastAPI entrypoint for Hiring Automation."""

from fastapi import FastAPI
import psycopg

from app.api.routes import router as api_router
from app.config import get_settings
from app.llm import get_llm_status

settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.2.0")
app.include_router(api_router)


@app.get("/health")
def health_check(check_db: bool = False) -> dict:
    """Verify API readiness, masked database target, and optional live DB connectivity."""
    db_connected: bool | None = None
    db_error: str | None = None
    if check_db:
        try:
            with psycopg.connect(settings.database_url, connect_timeout=2) as conn:
                conn.execute("SELECT 1")
            db_connected = True
        except Exception as exc:  # noqa: BLE001
            db_connected = False
            db_error = str(exc)

    payload: dict = {
        "status": "ok",
        "phase": "phase-2",
        "env": settings.app_env,
        "database_url": settings.masked_database_url(),
    }
    if check_db:
        payload["database_connected"] = db_connected
        if db_error:
            payload["database_error"] = db_error
    return payload


@app.get("/llm/status")
def llm_status() -> dict:
    """Inspect configured free LLM providers without leaking secrets."""
    return get_llm_status()
