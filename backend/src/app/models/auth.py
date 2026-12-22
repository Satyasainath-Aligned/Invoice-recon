"""Pydantic schemas for registration, login, tokens, and user management."""
import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9_.-]{3,50}$")
RoleName = Literal["viewer", "clerk", "admin"]


class RegisterIn(BaseModel):
    """Payload to register a new user account (always initialized as 'viewer')."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    username: str = Field(min_length=3, max_length=50)
    email: str = Field(min_length=5, max_length=255)
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def valid_username(cls, value: str) -> str:
        if not USERNAME_PATTERN.match(value):
            raise ValueError("username must be 3-50 chars using letters, numbers, '.', '_' or '-'")
        return value.lower()

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        lowered = value.lower()
        if not EMAIL_PATTERN.match(lowered):
            raise ValueError("must be a valid email address")
        return lowered


class LoginIn(BaseModel):
    """JSON login payload accepting either username or email."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    username_or_email: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    """Public user representation without sensitive password fields."""

    user_id: int
    username: str
    email: str
    full_name: str
    role: RoleName
    is_active: bool
    created_at: datetime


class TokenOut(BaseModel):
    """Access token envelope returned after successful authentication."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class RoleUpdateIn(BaseModel):
    """Admin request to update a user's RBAC role."""

    model_config = ConfigDict(extra="forbid")
    role: RoleName


class StatusUpdateIn(BaseModel):
    """Admin request to enable or disable a user account."""

    model_config = ConfigDict(extra="forbid")
    is_active: bool

class AdminCreateUserIn(RegisterIn):
    """Admin request to create an employee with an explicit role."""

    role: RoleName