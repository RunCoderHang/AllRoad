import datetime
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class BootstrapRequest(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8)


class LoginRequest(BaseModel):
    username: str
    password: str
    remember_me: bool = False
    device_name: str | None = None
    platform: Literal["web", "cli", "ios", "macos"] | None = None

    @model_validator(mode="after")
    def _check_device_pair(self) -> "LoginRequest":
        if (self.device_name is None) != (self.platform is None):
            raise ValueError("device_name 与 platform 必须同时提供或同时省略")
        return self


class RefreshRequest(BaseModel):
    refresh_token: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: int


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    status: str
    created_at: datetime.datetime


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    platform: str
    last_seen_at: datetime.datetime | None = None
    revoked: bool