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


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    agent_id: uuid.UUID | None = None
    model_id: uuid.UUID | None = None
    created_at: datetime.datetime
    updated_at: datetime.datetime


class ConversationListOut(BaseModel):
    items: list[ConversationOut]
    next_cursor: str | None = None


class CreateConversationRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    agent_id: uuid.UUID | None = None
    model_id: uuid.UUID | None = None


class UpdateConversationRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    agent_id: uuid.UUID | None = None
    model_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _no_null_title(self) -> "UpdateConversationRequest":
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("title 不能为 null")
        return self


class MessageOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    metadata: dict = Field(default_factory=dict)
    seq: int
    created_at: datetime.datetime


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=100000)
    model_id: uuid.UUID | None = None
    reply_to: uuid.UUID | None = None