"""Validated API request and response models."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator, model_validator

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

    purchase_amount: int = Field(strict=True, ge=4, le=100_000_000)
    first_payment_date: date
    late_days: list[StrictInt] = Field(
        default_factory=lambda: [0, 0, 0, 0], min_length=4, max_length=4
    )

    @model_validator(mode="after")
    def validate_calendar(self):
        for index, delay in enumerate(self.late_days):
            if self.first_payment_date > date.max - timedelta(days=7 * index + delay):
                raise ValueError("Simulation exceeds the calendar range")
        return self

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

    @model_validator(mode="after")
    def validate_consent_payload(self):
        if self.profile_storage_consent is True and self.profile is None:
            raise ValueError("profile is required when enabling profile storage consent")
        if self.profile is not None and self.profile_storage_consent is not True:
            raise ValueError("profile values require explicit storage consent")
        return self


class DisableUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: Literal[False]
    version: int = Field(strict=True, gt=0)


class UserListResponse(BaseModel):
    items: list[UserResponse]
    page: int
    page_size: int
    total: int


class ClockAdvanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days: StrictInt
    version: int = Field(strict=True, gt=0, le=2**63 - 1)

    @field_validator("days")
    @classmethod
    def allowed_days(cls, value: int) -> int:
        if value not in (1, 7):
            raise ValueError("days must be 1 or 7")
        return value


class ClockResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, gt=0, le=2**63 - 1)


class ClockResponse(BaseModel):
    today: date
    version: int


class WalletTopUpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: str = Field(pattern=r"^(0|[1-9][0-9]{0,8})\.[0-9]{2}$")
    idempotency_key: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def validate_topup(self):
        if self.amount == "0.00" or not self.idempotency_key.strip():
            raise ValueError("Top-ups require a positive amount and a non-blank key")
        return self


class UnderwritingApplicationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(min_length=1, max_length=64)
    profile: SyntheticProfileInput | None = None
    profile_storage_consent: StrictBool = False
    first_due_date: date | None = None

    @model_validator(mode="after")
    def require_profile_when_consenting(self):
        if self.profile_storage_consent and self.profile is None:
            raise ValueError("profile is required when profile_storage_consent is true")
        return self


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


class CustomProductCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    price: str = Field(pattern=r"^(0|[1-9][0-9]{0,8})\.[0-9]{2}$")

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


class PaymentPlanIntervalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    interval_days: StrictInt = Field(ge=1, le=365)
    version: StrictInt = Field(gt=0, le=2**63 - 1)
