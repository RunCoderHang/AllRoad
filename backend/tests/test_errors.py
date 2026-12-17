"""错误响应契约：所有失败响应都应是统一 Error{code,message,details} 结构。"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_validation_error_uses_unified_envelope() -> None:
    # device_name 与 platform 未成对提供 → Pydantic 校验失败
    resp = client.post(
        "/v1/auth/login",
        json={"username": "allroad", "password": "password123", "device_name": "MacBook"},
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["message"]
    assert isinstance(body["details"]["errors"], list)


def test_invalid_platform_uses_unified_envelope() -> None:
    resp = client.post(
        "/v1/auth/login",
        json={"username": "allroad", "password": "password123", "device_name": "dev", "platform": "windows"},
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == "VALIDATION_ERROR"


def test_missing_field_uses_unified_envelope() -> None:
    resp = client.post("/v1/auth/login", json={"username": "allroad"})
    assert resp.status_code == 422
    assert resp.json()["code"] == "VALIDATION_ERROR"


def test_not_found_uses_unified_envelope() -> None:
    resp = client.get("/v1/does-not-exist")
    assert resp.status_code == 404
    body = resp.json()
    assert body["code"] == "RESOURCE_NOT_FOUND"
    assert "message" in body


def test_missing_bearer_token_uses_unified_envelope() -> None:
    resp = client.get("/v1/me")
    assert resp.status_code == 401
    assert resp.json()["code"] == "AUTH_TOKEN_INVALID"
