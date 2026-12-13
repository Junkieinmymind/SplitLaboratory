"""Validated API request and response models."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator

HistoryStatus = Literal["on_time", "no_history", "late"]
MoneyString = str


class AssessmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    income: int = Field(strict=True, ge=0, le=100_000_000)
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


class SyntheticProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    income: str = Field(pattern=r"^(0|[1-9][0-9]{0,8})\.[0-9]{2}$")
    monthly_expenses: str = Field(pattern=r"^(0|[1-9][0-9]{0,8})\.[0-9]{2}$")
    existing_obligations: str = Field(pattern=r"^(0|[1-9][0-9]{0,8})\.[0-9]{2}$")


class UpdateMeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, gt=0)
    display_name: str | None = Field(default=None, max_length=80)
    profile_storage_consent: StrictBool | None = None
    profile: SyntheticProfileInput | None = None

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("profile")
    @classmethod
    def validate_consent_payload(cls, value: SyntheticProfileInput | None, info):
        consent = info.data.get("profile_storage_consent")
        if consent is True and value is None:
            raise ValueError("profile is required when enabling profile storage consent")
        if consent is False and value is not None:
            raise ValueError("profile must be omitted when revoking profile storage consent")
        if value is not None and consent is not True:
            raise ValueError("profile values can only be sent with explicit storage consent")
        return value


class DisableUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: Literal[False]
    version: int = Field(strict=True, gt=0)


class UserListResponse(BaseModel):
    items: list[UserResponse]
    page: int
    page_size: int
    total: int


class WalletTopUpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: str = Field(pattern=r"^(0|[1-9][0-9]{0,8})\.[0-9]{2}$")
    idempotency_key: str = Field(min_length=1, max_length=128)


class UnderwritingApplicationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(min_length=1, max_length=64)
    profile: SyntheticProfileInput | None = None
    profile_storage_consent: StrictBool = False
    first_due_date: date | None = None

    @field_validator("profile")
    @classmethod
    def require_profile_when_consenting(cls, value, info):
        if info.data.get("profile_storage_consent") is True and value is None:
            raise ValueError("profile is required when profile_storage_consent is true")
        return value


class ProductCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)
    description: str | None = None
    category: str = Field(min_length=1, max_length=40)
    price: str = Field(pattern=r"^(0|[1-9][0-9]{0,8})\.[0-9]{2}$")
    is_active: bool = True


class ProductUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, gt=0)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    category: str | None = Field(default=None, min_length=1, max_length=40)
    price: str | None = Field(default=None, pattern=r"^(0|[1-9][0-9]{0,8})\.[0-9]{2}$")
    is_active: bool | None = None


class ProductResponse(BaseModel):
    product_id: str
    name: str
    description: str | None
    category: str
    price: str
    is_active: bool
    version: int


