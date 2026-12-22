from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoint():
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["database"] == "ok"


def test_health_fails_when_configured_redis_is_unavailable(monkeypatch):
    import asyncio
    import app.main as main

    async def unavailable_cache():
        return None

    async def no_alert(_message):
        return False

    monkeypatch.setattr(main.settings, "redis_url", "redis://configured.invalid:6379/0")
    monkeypatch.setattr(main, "cache_client", unavailable_cache)
    monkeypatch.setattr(main, "send_outage_alert", no_alert)

    with TestClient(main.app) as client:
        response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["detail"] == {"database": "ok", "redis": "unavailable"}
