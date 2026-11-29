"""FastAPI application for the SplitLab interactive prototype."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from splitlab.agents import run_assessment
from splitlab.config import settings
from splitlab.schemas import AssessmentRequest, HealthResponse, SimulationRequest
from splitlab.simulator import simulate_schedule
from splitlab.store import EventStore

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent.parent
DATA_DIR = PROJECT_DIR / "data"

app = FastAPI(
    title="SplitLab API",
    description="Educational BNPL marketplace and payment simulator. Not a real lending service.",
    version="0.1.0",
)
app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")
event_store = EventStore(settings.database_path)


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(PACKAGE_DIR / "static" / "index.html")


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse()


@app.get("/api/products")
def products() -> list[dict[str, Any]]:
    products_file = DATA_DIR / "products.json"
    if products_file.exists():
        return json.loads(products_file.read_text(encoding="utf-8"))
    return [
        {"id": "headphones", "name": "Наушники", "price": 8_000, "category": "Электроника"},
        {"id": "keyboard", "name": "Клавиатура", "price": 5_500, "category": "Аксессуары"},
        {"id": "monitor", "name": "Монитор", "price": 18_000, "category": "Электроника"},
    ]


@app.post("/api/assess")
def assess(payload: AssessmentRequest) -> dict[str, Any]:
    result = run_assessment(payload.model_dump())
    decision = result["decision"]
    event_store.record("assessment", "approved" if decision["approved"] else "declined")
    return {
        "decision": decision,
        "explanation": result["explanation"],
        "explanation_mode": result["explanation_mode"],
        "notice": "Демонстрационная эвристика, не банковский скоринг и не кредитное решение.",
    }


@app.post("/api/simulate")
def simulate(payload: SimulationRequest) -> dict[str, Any]:
    result = simulate_schedule(
        purchase_amount=payload.purchase_amount,
        first_payment_date=payload.first_payment_date,
        late_days=payload.late_days,
    )
    event_store.record("simulation", "completed")
    return result


@app.get("/api/metrics")
def metrics() -> dict[str, int]:
    return event_store.metrics()
