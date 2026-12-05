"""Validated API request and response models."""

from __future__ import annotations

from datetime import date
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
