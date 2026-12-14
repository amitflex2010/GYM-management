import json
import logging

from pydantic import BaseModel

from app.core.errors import ConflictError
from app.core.logging import JsonFormatter


def test_meta_uses_data_envelope(client):
    response = client.get("/api/v1/meta")

    assert response.status_code == 200
    assert response.json()["data"] == {
        "name": "GymFlow",
        "api_version": "v1",
        "environment": "test",
    }


def test_request_id_is_echoed_when_valid_and_replaced_when_not(client):
    good = client.get("/health/live", headers={"X-Request-ID": "trace-12345678"})
    assert good.headers["X-Request-ID"] == "trace-12345678"

    bad = client.get("/health/live", headers={"X-Request-ID": "not valid!"})
    assert bad.headers["X-Request-ID"] != "not valid!"
    assert len(bad.headers["X-Request-ID"]) == 32


def test_unknown_route_uses_error_envelope(client):
    response = client.get("/api/v1/nope")

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_business_validation_and_unexpected_errors(app, client):
    class Payload(BaseModel):
        age: int

    @app.get("/_test/conflict")
    def conflict():
        raise ConflictError("Already exists.")

    @app.get("/_test/crash")
    def crash():
        raise RuntimeError("secret internal detail")

    @app.post("/_test/validate")
    def validate(payload: Payload):
        return payload

    response = client.get("/_test/conflict")
    assert (response.status_code, response.json()["error"]["code"]) == (409, "conflict")

    response = client.get("/_test/crash")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
    assert "secret internal detail" not in response.text

    response = client.post("/_test/validate", json={"age": "hunter2"})
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "body.age"
    assert "hunter2" not in response.text


def test_log_lines_are_json_and_drop_unknown_extras():
    record = logging.LogRecord("app", logging.INFO, __file__, 1, "hello", None, None)
    record.path = "/health/live"
    record.password = "hunter2"

    line = json.loads(JsonFormatter().format(record))

    assert line["message"] == "hello"
    assert line["path"] == "/health/live"
    assert "password" not in line
