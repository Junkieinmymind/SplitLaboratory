"""FastAPI application for the SplitLab interactive prototype."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from tortoise.contrib.fastapi import RegisterTortoise

from splitlab.agents import run_assessment
from splitlab.config import settings
from splitlab.db import build_tortoise_config
from splitlab.models import DemoEvent
from splitlab.schemas import AssessmentRequest, HealthResponse, SimulationRequest
from splitlab.simulator import simulate_schedule
from splitlab.store import read_metrics, record_event

PACKAGE_DIR = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_DIR / "data"


async def check_database_connection() -> None:
    await DemoEvent.exists()


def create_app(database_path: Path | None = None) -> FastAPI:
    """Create the application with an isolated, configurable SQLite database."""
    db_path = database_path or settings.database_path
    tortoise_config = build_tortoise_config(db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with RegisterTortoise(
            app,
            config=tortoise_config,
            generate_schemas=True,
            use_tz=True,
            timezone="UTC",
        ):
            yield

    application = FastAPI(
        title="SplitLab API",
        description=(
            "Educational BNPL marketplace and payment simulator. "
            "Not a real lending service."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )
    application.mount(
        "/static",
        StaticFiles(directory=PACKAGE_DIR / "static"),
        name="static",
    )

    @application.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(PACKAGE_DIR / "static" / "index.html")

    @application.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        await check_database_connection()
        return HealthResponse()

    @application.get("/api/products")
    def products() -> list[dict[str, Any]]:
        products_file = DATA_DIR / "products.json"
        if products_file.exists():
            return json.loads(products_file.read_text(encoding="utf-8"))
        return [
            {
                "id": "headphones",
                "name": "Наушники",
                "price": 8_000,
                "category": "Электроника",
            },
            {
                "id": "keyboard",
                "name": "Клавиатура",
                "price": 5_500,
                "category": "Аксессуары",
            },
            {
                "id": "monitor",
                "name": "Монитор",
                "price": 18_000,
                "category": "Электроника",
            },
        ]

    @application.post("/api/assess")
    async def assess(payload: AssessmentRequest) -> dict[str, Any]:
        result = run_assessment(payload.model_dump())
        decision = result["decision"]
        await record_event(
            "assessment",
            "approved" if decision["approved"] else "declined",
        )
        return {
            "decision": decision,
            "explanation": result["explanation"],
            "explanation_mode": result["explanation_mode"],
            "notice": (
                "Демонстрационная эвристика, не банковский скоринг "
                "и не кредитное решение."
            ),
        }

    @application.post("/api/simulate")
    async def simulate(payload: SimulationRequest) -> dict[str, Any]:
        result = simulate_schedule(
            purchase_amount=payload.purchase_amount,
            first_payment_date=payload.first_payment_date,
            late_days=payload.late_days,
        )
        await record_event("simulation", "completed")
        return result

    @application.get("/api/metrics")
    async def metrics() -> dict[str, int]:
        return await read_metrics()

    return application


app = create_app()
