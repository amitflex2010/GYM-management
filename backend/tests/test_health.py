from sqlalchemy import create_engine

from app.core.config import get_settings
from app.db.session import get_engine


def _unreachable_engine():
    url = get_settings().database_url.set(host="127.0.0.1", port=1)
    return create_engine(url, connect_args={"connect_timeout": 1})


def test_ready_when_database_is_reachable(database, client):
    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}


def test_database_outage_fails_readiness_but_not_liveness(app, client):
    app.dependency_overrides[get_engine] = _unreachable_engine

    ready = client.get("/health/ready")
    assert ready.status_code == 503
    assert ready.json()["error"]["code"] == "not_ready"
    assert get_settings().db_password.get_secret_value() not in ready.text

    assert client.get("/health/live").status_code == 200
