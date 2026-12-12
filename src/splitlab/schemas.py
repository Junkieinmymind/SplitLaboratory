"""Validated API request and response models."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator


HistoryStatus = Literal["on_time", "no_history", "late"]


class AssessmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    income: int = Field(
        strict=True,
        ge=0,
        le=100_000_000,
        description="Monthly income in RUB",
    )
    monthly_expenses: int = Field(strict=True, ge=0, le=100_000_000)
    existing_obligations: int = Field(strict=True, ge=0, le=100_000_000)
    history: HistoryStatus = "no_history"
    requested_amount: int = Field(strict=True, gt=0, le=100_000_000)


class SimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purchase_amount: int = Field(strict=True, gt=0, le=100_000_000)
    first_payment_date: date
    late_days: list[StrictInt] = Field(
        default_factory=lambda: [0, 0, 0, 0], min_length=4, max_length=4
    )

    @field_validator("late_days")
    @classmethod
    def validate_late_days(cls, value: list[int]) -> list[int]:
        if any(day < 0 or day > 90 for day in value):
            raise ValueError("late_days values must be between 0 and 90")
        return value


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    app: str = "SplitLab"
    version: str = "0.1.0"


class AuthRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=12, max_length=128)
    display_name: str | None = Field(default=None, max_length=80)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9._-]{3,64}", value):
            raise ValueError(
                "username must contain 3-64 ASCII letters, digits, dot, underscore or hyphen"
            )
        return value

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class AuthLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9._-]{3,64}", value):
            raise ValueError("invalid username")
        return value


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class UserResponse(BaseModel):
    user_id: str
    username: str
    role: Literal["user", "admin"]
    display_name: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    version: int


class UpdateMeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, gt=0)
    display_name: str | None = Field(max_length=80)

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class DisableUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: Literal[False]
    version: int = Field(strict=True, gt=0)



class UserListResponse(BaseModel):
    items: list[UserResponse]
    page: int
    page_size: int
    total: int
