import pytest
from pydantic import ValidationError

from app.schemas import BootstrapRequest, ChangePasswordRequest, LoginRequest


def test_login_request_valid_without_device() -> None:
    req = LoginRequest(username="allroad", password="password123")
    assert req.remember_me is False
    assert req.device_name is None and req.platform is None


def test_login_request_valid_with_device_pair() -> None:
    req = LoginRequest(username="allroad", password="password123", device_name="MacBook", platform="macos")
    assert req.platform == "macos"


@pytest.mark.parametrize("platform", ["windows", "android", "desktop", ""])
def test_login_request_rejects_unknown_platform(platform: str) -> None:
    with pytest.raises(ValidationError):
        LoginRequest(username="allroad", password="password123", device_name="dev", platform=platform)


def test_login_request_requires_device_pair() -> None:
    with pytest.raises(ValidationError):
        LoginRequest(username="allroad", password="password123", device_name="MacBook")
    with pytest.raises(ValidationError):
        LoginRequest(username="allroad", password="password123", platform="web")


def test_bootstrap_password_min_length() -> None:
    with pytest.raises(ValidationError):
        BootstrapRequest(username="allroad", password="short")
    assert BootstrapRequest(username="allroad", password="12345678").password == "12345678"


def test_change_password_new_password_min_length() -> None:
    with pytest.raises(ValidationError):
        ChangePasswordRequest(current_password="old-password", new_password="1234567")


def test_login_request_token_mode_default_and_cookie() -> None:
    assert LoginRequest(username="allroad", password="password123").token_mode == "bearer"
    req = LoginRequest(username="allroad", password="password123", token_mode="cookie")
    assert req.token_mode == "cookie"
    with pytest.raises(ValidationError):
        LoginRequest(username="allroad", password="password123", token_mode="header")


def test_refresh_request_token_optional() -> None:
    from app.schemas import RefreshRequest

    assert RefreshRequest().refresh_token is None
    assert RefreshRequest(refresh_token="abc").refresh_token == "abc"
