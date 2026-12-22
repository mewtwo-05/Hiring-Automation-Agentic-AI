"""Phase 5 backend integration test verifying CORS headers for Next.js frontend."""

from fastapi.testclient import TestClient

from app.main import app


def test_cors_allows_nextjs_origin() -> None:
    client = TestClient(app)
    for origin in ("http://localhost:3000", "http://10.172.237.147:3000"):
        resp = client.options(
            "/api/workflows/start",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
            },
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == origin
