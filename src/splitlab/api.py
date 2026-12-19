"""FastAPI application for the SplitLab interactive prototype."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from tortoise import connections
from tortoise.contrib.fastapi import RegisterTortoise

from splitlab.agents import run_assessment
from splitlab.auth import create_auth_router
from splitlab.bnpl_api import create_bnpl_router, seed_catalogue
from splitlab.config import settings
from splitlab.daily_backup import daily_backups
from splitlab.db import build_tortoise_config
from splitlab.migrate import needs_schema_creation
from splitlab.schemas import AssessmentRequest, HealthResponse, SimulationRequest
from splitlab.simulator import simulate_schedule
from splitlab.store import read_metrics, record_event

PACKAGE_DIR = Path(__file__).resolve().parent
UI_VERSION = hashlib.sha256(b"".join(
    (PACKAGE_DIR / "static" / name).read_bytes() for name in ("index.html", "styles.css", "app.js")
)).hexdigest()[:12]


def create_app(
    database_path: Path | None = None,
    *,
    auth_secret_key: str | None = None,
    auth_token_ttl_minutes: int | None = None,
) -> FastAPI:
    """Create the app with isolated SQLite storage and secured C1/BNPL v1 routes."""
    db_path = database_path or settings.database_path
    secret = settings.auth_jwt_secret if auth_secret_key is None else auth_secret_key
    token_ttl = (
        settings.auth_token_ttl_minutes
        if auth_token_ttl_minutes is None
        else auth_token_ttl_minutes
    )
    auth_ready = bool(secret and len(secret) >= 32)
    if not 5 <= token_ttl <= 24 * 60:
        raise RuntimeError("AUTH_TOKEN_TTL_MINUTES must be between 5 and 1440")
    if settings.wallet_max_topup_minor <= 0:
        raise RuntimeError("WALLET_MAX_TOPUP_MINOR must be positive")
    if settings.app_env in {"production", "prod", "public"} and not auth_ready:
        raise RuntimeError(
            "AUTH_JWT_SECRET must be configured with at least 32 characters "
            "before a public/production launch"
        )

    tortoise_config = build_tortoise_config(db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with RegisterTortoise(
            app,
            config=tortoise_config,
            generate_schemas=needs_schema_creation(db_path),
            use_tz=True,
            timezone="UTC",
        ):
            await seed_catalogue()
            async with daily_backups(db_path):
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

    @application.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = str(uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-SplitLab-UI"] = UI_VERSION
        if request.url.path == "/" or request.url.path.startswith(("/static/", "/api/")):
            response.headers["Cache-Control"] = "no-store"
        return response

    @application.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException):
        if not request.url.path.startswith("/api/v1/"):
            return JSONResponse(
                status_code=exc.status_code,
                content={"detail": exc.detail},
                headers=exc.headers,
            )
        code_by_status = {
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            409: "CONFLICT",
            422: "VALIDATION_ERROR",
            503: "SERVICE_UNAVAILABLE",
        }
        raw_detail = exc.detail
        explicit_message = None
        if isinstance(raw_detail, dict):
            detail_code = raw_detail.get("code")
            explicit_message = raw_detail.get("message")
            detail = detail_code if isinstance(detail_code, str) else ""
        else:
            detail = raw_detail if isinstance(raw_detail, str) else ""
        known_detail_codes = {
            "username_exists": "USERNAME_EXISTS",
            "auth_not_configured": "AUTH_NOT_CONFIGURED",
            "cannot_disable_self": "CANNOT_DISABLE_SELF",
            "user_not_active": "UNAUTHORIZED",
            "idempotency_conflict": "IDEMPOTENCY_CONFLICT",
        }
        code = known_detail_codes.get(
            detail,
            detail if detail.isupper() and len(detail) <= 64 else code_by_status.get(
                exc.status_code, "REQUEST_ERROR"
            ),
        )
        if code in {"TELEGRAM_INVALID", "TELEGRAM_NOT_LINKED", "TELEGRAM_CONFLICT"}:
            logging.getLogger(__name__).warning("Telegram launch rejected (%s)", code)
        message_by_code = {
            "UNAUTHORIZED": "Требуется действующая авторизация.",
            "FORBIDDEN": "Недостаточно прав для выполнения операции.",
            "NOT_FOUND": "Запрошенный объект не найден.",
            "VALIDATION_ERROR": "Запрос не прошёл проверку формата и ограничений.",
            "AUTH_UNAVAILABLE": "Авторизация временно недоступна. Повтори запрос немного позже.",
            "VERSION_CONFLICT": "Объект изменён другим действием.",
            "INSUFFICIENT_FUNDS": "Недостаточно средств на виртуальном балансе.",
            "IDEMPOTENCY_CONFLICT": "Ключ идемпотентности уже использован для другой операции.",
            "APPLICATION_NOT_APPROVED": "Заказ можно создать только по одобренной заявке.",
            "INCOMPLETE_PAYMENT_PLAN": "У заказа не найден график платежей.",
            "INSTALLMENT_ALREADY_PAID": "Этот платёж уже оплачен.",
            "INSTALLMENT_NOT_PAYABLE": "Этот платёж сейчас нельзя оплатить.",
            "OVERDUE_ACTIVE": "У пользователя есть непогашенный платёж со статусом overdue.",
            "AUTH_NOT_CONFIGURED": "Авторизация не настроена для этого окружения.",
            "USERNAME_EXISTS": "Имя пользователя уже занято.",
            "CANNOT_DISABLE_SELF": "Администратор не может отключить собственную учётную запись.",
            "TOPUP_LIMIT_EXCEEDED": "Сумма пополнения превышает максимальный учебный лимит.",
            "AMOUNT_TOO_SMALL": "Сумма покупки слишком мала для четырёх положительных платежей.",
            "PRODUCT_INACTIVE": "Товар снят с продажи или недоступен.",
            "PRODUCT_EXISTS": "Товар с таким идентификатором уже существует.",
            "PROFILE_REQUIRED": "Передайте синтетический профиль или сохраните его с явным согласием.",
            "AMOUNT_PRECISION_UNSUPPORTED": "Недопустимая точность денежного значения.",
            "APPLICATION_HAS_PAYMENTS": "Нельзя удалить заявку с оплаченными платежами.",
            "CUSTOM_PRODUCT_LIMIT": "Достигнут лимит собственных товаров.",
            "PLAN_NOT_ACTIVE": "График платежей неактивен или уже завершён.",
            "INVALID_PAYMENT_PLAN": "У графика платежей нет платежей для изменения.",
            "PAYMENT_ORDER": "Нельзя переносить взносы перед оплаченным.",
            "INVALID_DUE_DATE": "Новый срок уже прошёл.",
            "INSTALLMENT_NOT_FOUND": "Платёж не найден.",
            "PAYMENT_PLAN_NOT_FOUND": "График платежей не найден.",
            "REMINDER_FACTS_STALE": "Данные платежа изменились. Обнови напоминания.",
            "REMINDER_OWNER_MISMATCH": "Нет доступа к этому платежу.",
            "CONFLICT": "Операция конфликтует с текущим состоянием. Обнови данные и попробуй снова.",
            "SERVICE_UNAVAILABLE": "Сервис временно недоступен. Повтори запрос немного позже.",
            "CLOCK_MIGRATION_REQUIRED": "Требуется обновление базы для персональной учебной даты.",
            "TELEGRAM_DISABLED": "Вход через Telegram отключён на сервере.",
            "TELEGRAM_INVALID": "Не удалось подтвердить запуск Telegram. Открой приложение заново через /app.",
            "TELEGRAM_NOT_LINKED": "Telegram ещё не привязан к учебному аккаунту.",
            "TELEGRAM_CONFLICT": "Этот Telegram уже связан с другим аккаунтом.",
            "REQUEST_ERROR": "Не удалось выполнить запрос.",
        }
        message = message_by_code.get(code)
        if not message:
            if isinstance(explicit_message, str) and explicit_message.strip():
                message = explicit_message.strip()
            elif exc.status_code == 422:
                message = "Проверь формат и значения полей."
            elif isinstance(detail, str) and detail and detail != code:
                message = detail
            else:
                message = "Не удалось выполнить запрос."
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": code,
                    "message": message,
                    "details": None,
                    "request_id": request.state.request_id,
                }
            },
            headers=exc.headers,
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        if not request.url.path.startswith("/api/v1/"):
            legacy_errors = [
                {
                    "type": error.get("type", "validation_error"),
                    "loc": [str(part) for part in error.get("loc", ())],
                    "msg": error.get("msg", "Invalid value"),
                }
                for error in exc.errors()
            ]
            return JSONResponse(
                status_code=422,
                content={"detail": legacy_errors},
            )
        issues = [
            {
                "location": [str(part) for part in error.get("loc", ())],
                "message": error.get("msg", "Invalid value"),
                "type": error.get("type", "validation_error"),
            }
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Запрос не прошёл проверку формата и ограничений.",
                    "details": {"issues": issues},
                    "request_id": request.state.request_id,
                }
            },
        )

    application.mount(
        "/static",
        StaticFiles(directory=PACKAGE_DIR / "static"),
        name="static",
    )
    auth_router, current_user, require_admin = create_auth_router(secret, token_ttl)
    application.include_router(auth_router)
    if auth_ready and settings.telegram_bot_token:
        from splitlab.telegram_access import telegram_router

        application.include_router(telegram_router(settings.telegram_bot_token, secret, token_ttl, current_user))
    application.include_router(create_bnpl_router(current_user, require_admin, secret))
    application.state.get_current_user = current_user
    application.state.require_admin = require_admin

    @application.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(PACKAGE_DIR / "static" / "index.html")

    @application.get("/favicon.ico", include_in_schema=False)
    def favicon() -> FileResponse:
        return FileResponse(PACKAGE_DIR / "static" / "favicon.svg", media_type="image/svg+xml")

    @application.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        try:
            await connections.get("default").execute_query("SELECT 1")
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail="database_unavailable",
            ) from exc
        return HealthResponse()

    @application.get("/api/products")
    def products() -> list[dict[str, Any]]:
        products_file = PACKAGE_DIR / "data" / "products.json"
        try:
            products = json.loads(products_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=500,
                detail="product_catalog_unavailable",
            ) from exc
        return products

    @application.post("/api/assess")
    async def assess(payload: AssessmentRequest) -> dict[str, Any]:
        result = await asyncio.to_thread(run_assessment, payload.model_dump())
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
