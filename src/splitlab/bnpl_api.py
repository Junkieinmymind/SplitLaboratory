"""Authenticated REST v1 routes for the SplitLab educational BNPL domain."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from tortoise.exceptions import IntegrityError
from tortoise.transactions import in_transaction

from splitlab.bnpl import (
    BNPLServiceError,
    DomainConflict,
    InsufficientFunds,
    ResourceNotFound,
    effective_plan_interval,
    get_payment_plan_for_user,
    get_wallet,
    pay_installment,
    payment_plan_payload,
    top_up_wallet,
)
from splitlab.config import settings
from splitlab.custom_products import (
    CUSTOM_PRODUCT_CATEGORY,
    CUSTOM_PRODUCT_DESCRIPTION,
    MAX_CUSTOM_PRODUCTS,
    custom_product_id,
    custom_product_prefix,
    is_custom_product_owned_by,
)
from splitlab.pilot import pilot_report
from splitlab.payment_summary import payment_totals
from splitlab.money import MoneyFormatError, format_money, parse_money
from splitlab.models import (
    ApplicationReplay,
    AuditLog,
    DemoProfile,
    Installment,
    Order,
    Payment,
    PaymentPlan,
    PersonalClock,
    Product,
    Reminder,
    UnderwritingApplication,
    UnderwritingDecision,
    User,
    Wallet,
    WalletTransaction,
)
from splitlab.schemas import (
    ClockAdvanceRequest,
    ClockResetRequest,
    ClockResponse,
    CustomProductCreateRequest,
    PaymentPlanIntervalRequest,
    ProductCreateRequest,
    ProductResponse,
    ProductUpdateRequest,
    SyntheticProfileInput,
    UnderwritingApplicationRequest,
    WalletTopUpRequest,
)
from splitlab.underwriting import (
    replay_application,
    ENGINE_VERSION,
    RULESET_VERSION,
    RISK_CONFIG_SNAPSHOT,
    create_application_bundle,
    get_history_kind,
    get_active_overdue,
)
from splitlab.risk import calculate_limit_minor
from splitlab import timeline
from splitlab.explanations import explain_async

DEMO_NOTICE = (
    "Это учебная симуляция. Баланс и операции виртуальные; реальные деньги "
    "не переводятся и не списываются."
)
CATALOG_CATEGORIES = {"Электроника", "Аксессуары", "Обучение"}


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code, detail={"code": code, "message": message}
    )


def _parse_query_money(value: str, field_name: str) -> int:
    try:
        return parse_money(value)
    except MoneyFormatError as exc:
        raise _error(422, "VALIDATION_ERROR", f"{field_name}: {exc}") from exc


def _product_payload(product: Product) -> dict[str, Any]:
    return {
        "product_id": product.product_id,
        "name": product.name,
        "description": product.description,
        "category": product.category,
        "price": format_money(product.price_minor),
        "is_active": product.is_active,
        "version": product.version,
    }


def _installment_payload(item: Installment) -> dict[str, Any]:
    return {
        "installment_id": item.installment_id,
        "sequence_no": item.sequence_no,
        "amount": format_money(item.amount_minor),
        "due_date": item.due_date.isoformat(),
        "status": item.status,
        "paid_at": item.paid_at,
        "late_fee": format_money(item.late_fee_minor),
        "version": item.version,
    }


async def _group_installments(plans: list[PaymentPlan]) -> dict[str, list[Installment]]:
    groups: dict[str, list[Installment]] = {plan.plan_id: [] for plan in plans}
    if groups:
        for item in await Installment.filter(plan_id__in=list(groups)).order_by("sequence_no"):
            groups[item.plan_id].append(item)
    return groups


async def _order_payloads(orders: list[Order]) -> list[dict[str, Any]]:
    """Load related records once per page of user-scoped orders."""
    if not orders:
        return []
    products = await Product.filter(product_id__in={row.product_id for row in orders})
    by_product = {p.product_id: p for p in products}
    plans = await PaymentPlan.filter(order_id__in=[row.order_id for row in orders])
    by_order = {plan.order_id: plan for plan in plans}
    groups = await _group_installments(plans)
    results = []
    for order in orders:
        plan = by_order.get(order.order_id)
        results.append(_order_payload(order, by_product.get(order.product_id), plan,
                                      groups[plan.plan_id] if plan else []))
    return results


def _order_payload(order: Order, product: Product | None, plan: PaymentPlan | None,
                   installments: list[Installment]) -> dict[str, Any]:
    return {
        "order_id": order.order_id,
        "application_id": order.application_id,
        "product": _product_payload(product) if product is not None else None,
        "total": format_money(order.total_minor),
        "status": order.status,
        "created_at": order.created_at,
        "version": order.version,
        "payment_plan": (
            {
                "plan_id": plan.plan_id,
                "payments_count": plan.payments_count,
                "interval_days": effective_plan_interval(plan, list(installments)),
                "first_due_date": plan.first_due_date.isoformat(),
                "status": plan.status,
                "version": plan.version,
                "installments": [_installment_payload(x) for x in installments],
            }
            if plan is not None
            else None
        ),
    }


async def _application_payloads(rows: list[UnderwritingApplication]) -> list[dict[str, Any]]:
    if not rows:
        return []
    ids = [row.application_id for row in rows]
    decisions = await UnderwritingDecision.filter(application_id__in=ids)
    by_id = {item.application_id: item for item in decisions}
    orders = await Order.filter(application_id__in=ids)
    by_application = {item["application_id"]: item for item in await _order_payloads(orders)}
    return [_application_payload(row, by_id.get(row.application_id),
                                 by_application.get(row.application_id)) for row in rows]


def _application_payload(application: UnderwritingApplication, decision: UnderwritingDecision | None,
                         order: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "application": {
            "application_id": application.application_id,
            "product_id": application.product_id,
            "price": format_money(application.price_minor),
            "status": application.status,
            "created_at": application.created_at,
            "version": application.version,
        },
        "decision": (
            {
                "decision_id": decision.decision_id,
                "status": decision.decision,
                "limit": format_money(decision.limit_minor),
                "history_kind": decision.history_kind,
                "reasons": [
                    {
                        "code": item["code"],
                        "params": {
                            ("price" if key == "price_minor" else "limit"): format_money(value)
                            if key in {"price_minor", "limit_minor"}
                            else value
                            for key, value in item.get("params", {}).items()
                        },
                    }
                    for item in decision.reasons
                ],
                "explanation": decision.explanation,
                "explanation_source": decision.explanation_source,
                "engine_version": decision.engine_version,
                "ruleset_version": decision.ruleset_version,
                "created_at": decision.created_at,
            }
            if decision is not None
            else None
        ),
        "order": order,
    }


def _profile_minor(profile: Any) -> dict[str, int]:
    try:
        return {
            "income_minor": parse_money(profile.income),
            "expenses_minor": parse_money(profile.monthly_expenses),
            "obligations_minor": parse_money(profile.existing_obligations),
        }
    except MoneyFormatError as exc:
        raise _error(422, "VALIDATION_ERROR", str(exc)) from exc


async def _resolve_profile(
    user_id: str,
    supplied_profile: Any | None,
) -> tuple[dict[str, int], dict[str, int] | None]:
    """Return profile values in kopecks and separately the opt-in write payload."""
    if supplied_profile is not None:
        return _profile_minor(supplied_profile), None
    stored = await DemoProfile.filter(user_id=user_id).first()
    if stored is None:
        raise _error(
            422,
            "PROFILE_REQUIRED",
            "Передайте синтетический профиль или отдельно сохраните его с opt-in.",
        )
    profile = {
        "income_minor": stored.monthly_income_minor,
        "expenses_minor": stored.monthly_expenses_minor,
        "obligations_minor": stored.monthly_obligations_minor,
    }
    return profile, None


def _risk_inputs(profile: dict[str, int]) -> dict[str, int]:
    return {
        "income_minor": profile["income_minor"],
        "monthly_expenses_minor": profile["expenses_minor"],
        "existing_obligations_minor": profile["obligations_minor"],
    }


def create_bnpl_router(current_user_dependency, admin_dependency, secret: str | None):
    """Build the v1 domain router using the same DB-backed C1 identity as Auth."""
    router = APIRouter(prefix="/api/v1", tags=["BNPL"])

    async def synced_user(user: User = Depends(current_user_dependency)):
        await timeline.refresh_schedule(user.user_id)
        return user

    @router.get("/clock/me", response_model=ClockResponse)
    async def read_clock(user: User = Depends(current_user_dependency)):
        if not await timeline.clock_available():
            raise HTTPException(status_code=503, detail="CLOCK_MIGRATION_REQUIRED")
        clock, _ = await PersonalClock.get_or_create(
            user_id=user.user_id,
            defaults={"clock_id": str(uuid4()), "today": datetime.now(UTC).date()},
        )
        return ClockResponse(today=clock.today, version=clock.version)

    @router.post("/clock/me/advance", response_model=ClockResponse)
    async def advance_clock(
        payload: ClockAdvanceRequest, user: User = Depends(current_user_dependency)
    ):
        async with in_transaction() as connection:
            if not await timeline.clock_available(connection):
                raise HTTPException(status_code=503, detail="CLOCK_MIGRATION_REQUIRED")
            current = PersonalClock.filter(user_id=user.user_id, version=payload.version)
            clock = await current.using_db(connection).first()
            if clock is None:
                raise HTTPException(status_code=409, detail="VERSION_CONFLICT")
            if clock.today > date.max - timedelta(days=payload.days):
                raise HTTPException(status_code=422, detail="VALIDATION_ERROR")
            today = clock.today + timedelta(days=payload.days)
            version = clock.version + 1
            changed = await current.using_db(connection).update(
                today=today, version=version, updated_at=datetime.now(UTC)
            )
            if changed != 1:
                raise HTTPException(status_code=409, detail="VERSION_CONFLICT")
            await timeline.sync_schedule(
                user.user_id, connection, now=datetime.combine(today, time.min, tzinfo=UTC)
            )
        return ClockResponse(today=today, version=version)

    @router.post("/clock/me/reset", response_model=ClockResponse)
    async def reset_clock(
        payload: ClockResetRequest, user: User = Depends(current_user_dependency)
    ):
        async with in_transaction() as connection:
            if not await timeline.clock_available(connection):
                raise HTTPException(status_code=503, detail="CLOCK_MIGRATION_REQUIRED")
            current = PersonalClock.filter(user_id=user.user_id, version=payload.version)
            clock = await current.using_db(connection).first()
            if clock is None:
                raise HTTPException(status_code=409, detail="VERSION_CONFLICT")
            today = datetime.now(UTC).date()
            version = clock.version + 1
            changed = await current.using_db(connection).update(
                today=today, version=version, updated_at=datetime.now(UTC)
            )
            if changed != 1:
                raise HTTPException(status_code=409, detail="VERSION_CONFLICT")
            await timeline.sync_schedule(
                user.user_id, connection, now=datetime.combine(today, time.min, tzinfo=UTC)
            )
        return ClockResponse(today=today, version=version)

    @router.get("/admin/analytics")
    async def weekly_analytics(response: Response, _: User = Depends(admin_dependency)):
        response.headers["Cache-Control"] = "no-store"
        return await pilot_report()

    @router.get("/users/me/summary")
    async def payment_summary(user: User = Depends(synced_user)):
        return await payment_totals(user.user_id)

    @router.get("/wallets/me")
    async def wallet_me(user: User = Depends(current_user_dependency)):
        try:
            wallet = await get_wallet(user.user_id)
        except ResourceNotFound as exc:
            raise _error(404, "NOT_FOUND", str(exc)) from exc
        return {
            "wallet_id": wallet["wallet_id"],
            "balance": format_money(wallet["balance_minor"]),
            "version": wallet["version"],
            "notice": DEMO_NOTICE,
        }

    @router.get("/wallets/me/transactions")
    async def wallet_transactions(
        kind: str | None = None,
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        user: User = Depends(current_user_dependency),
    ):
        try:
            wallet = await Wallet.filter(user_id=user.user_id).first()
            if wallet is None:
                raise ResourceNotFound()
            query = WalletTransaction.filter(wallet_id=wallet.wallet_id)
            if kind is not None:
                if kind not in {"seed_grant", "topup", "payment", "late_fee", "refund"}:
                    raise _error(422, "VALIDATION_ERROR", "Unknown wallet transaction kind")
                query = query.filter(kind=kind)
            total = await query.count()
            items = await (
                query.order_by("-created_at", "-tx_id")
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        except ResourceNotFound as exc:
            raise _error(404, "NOT_FOUND", str(exc)) from exc
        return {
            "items": [
                {
                    "tx_id": item.tx_id,
                    "kind": item.kind,
                    "amount": format_money(item.amount_minor),
                    "related_type": item.related_type,
                    "related_id": item.related_id,
                    "created_at": item.created_at,
                }
                for item in items
            ],
            "page": page,
            "page_size": page_size,
            "total": total,
        }

    @router.post("/wallets/me/topup", status_code=201)
    async def wallet_topup(
        payload: WalletTopUpRequest,
        response: Response,
        user: User = Depends(current_user_dependency),
    ):
        amount_minor = parse_money(payload.amount)
        try:
            result = await top_up_wallet(
                user.user_id,
                amount_minor,
                payload.idempotency_key,
                max_amount_minor=settings.wallet_max_topup_minor,
            )
        except ResourceNotFound as exc:
            raise _error(404, "NOT_FOUND", str(exc)) from exc
        except DomainConflict as exc:
            raise _error(409, exc.code, str(exc)) from exc
        except BNPLServiceError as exc:
            raise _error(exc.status_code, exc.code, str(exc)) from exc
        if result["already_processed"] and response is not None:
            response.status_code = 200
        return {
            "wallet_id": result["wallet_id"],
            "balance": format_money(result["balance_minor"]),
            "version": result["version"],
            "transaction": {
                "tx_id": result["transaction"]["tx_id"],
                "kind": result["transaction"]["kind"],
                "amount": format_money(result["transaction"]["amount_minor"]),
                "created_at": result["transaction"]["created_at"],
            },
            "already_processed": result["already_processed"],
            "notice": DEMO_NOTICE,
        }

    @router.get("/products", response_model=None)
    async def products(
        category: str | None = None,
        price_min: str | None = None,
        price_max: str | None = None,
        q: str | None = None,
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        user: User = Depends(current_user_dependency),
    ):
        query = Product.filter(is_active=True)
        if category:
            query = query.filter(category=category)
        if q:
            from tortoise.expressions import Q

            query = query.filter(Q(name__icontains=q) | Q(description__icontains=q))
        if price_min is not None:
            query = query.filter(
                price_minor__gte=_parse_query_money(price_min, "price_min")
            )
        if price_max is not None:
            query = query.filter(
                price_minor__lte=_parse_query_money(price_max, "price_max")
            )
        if price_min is not None and price_max is not None:
            if _parse_query_money(price_min, "price_min") > _parse_query_money(
                price_max, "price_max"
            ):
                raise _error(422, "VALIDATION_ERROR", "price_min exceeds price_max")
        total = await query.count()
        items = await (
            query.order_by("category", "name", "product_id")
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return {
            "items": [_product_payload(item) for item in items],
            "page": page,
            "page_size": page_size,
            "total": total,
        }

    @router.get("/products/custom")
    async def custom_products(
        user: User = Depends(current_user_dependency),
    ):
        items = await Product.filter(
            product_id__startswith=custom_product_prefix(user.user_id),
            is_active=False,
        ).order_by("-created_at", "product_id")
        return {"items": [_product_payload(item) for item in items]}

    @router.post("/products/custom", status_code=201, response_model=ProductResponse)
    async def create_custom_product(
        payload: CustomProductCreateRequest,
        response: Response,
        user: User = Depends(current_user_dependency),
    ):
        price_minor = parse_money(payload.price)
        if price_minor < 4:
            raise _error(
                422,
                "AMOUNT_TOO_SMALL",
                "Product price must be at least four kopecks to create four positive installments.",
            )
        product_id = custom_product_id(user.user_id, payload.name, price_minor)
        try:
            async with in_transaction() as connection:
                existing = await Product.filter(product_id=product_id).using_db(connection).first()
                if existing is not None:
                    response.status_code = 200
                    return _product_payload(existing)
                if (
                    await Product.filter(
                        product_id__startswith=custom_product_prefix(user.user_id),
                        is_active=False,
                    ).using_db(connection).count()
                    >= MAX_CUSTOM_PRODUCTS
                ):
                    raise _error(
                        409,
                        "CUSTOM_PRODUCT_LIMIT",
                        "Достигнут лимит собственных товаров.",
                    )
                product = await Product.create(
                    product_id=product_id,
                    name=payload.name,
                    description=CUSTOM_PRODUCT_DESCRIPTION,
                    category=CUSTOM_PRODUCT_CATEGORY,
                    price_minor=price_minor,
                    is_active=False,
                    using_db=connection,
                )
                await AuditLog.create(
                    audit_id=str(uuid4()),
                    actor_id=user.user_id,
                    action="product.custom.create",
                    entity_type="product",
                    entity_id=product.product_id,
                    details={"price_minor": price_minor},
                    using_db=connection,
                )
        except IntegrityError:
            existing = await Product.filter(product_id=product_id).first()
            if existing is None:
                raise
            response.status_code = 200
            return _product_payload(existing)
        return _product_payload(product)

    @router.get("/products/{product_id}", response_model=ProductResponse)
    async def product_detail(
        product_id: str,
        user: User = Depends(current_user_dependency),
    ):
        product = await Product.filter(product_id=product_id, is_active=True).first()
        if product is None:
            raise _error(404, "NOT_FOUND", "Product not found")
        return _product_payload(product)

    @router.post("/admin/products", status_code=201, response_model=ProductResponse)
    async def admin_create_product(
        payload: ProductCreateRequest,
        actor: User = Depends(admin_dependency),
    ):
        if payload.category not in CATALOG_CATEGORIES:
            raise _error(422, "VALIDATION_ERROR", "Unknown product category")
        price_minor = parse_money(payload.price)
        if price_minor < 4:
            raise _error(
                422,
                "AMOUNT_TOO_SMALL",
                "Product price must be at least four kopecks to create four positive installments.",
            )
        try:
            async with in_transaction() as connection:
                product = await Product.create(
                    product_id=payload.product_id,
                    name=payload.name.strip(),
                    description=payload.description,
                    category=payload.category,
                    price_minor=price_minor,
                    is_active=payload.is_active,
                    using_db=connection,
                )
                await AuditLog.create(
                    audit_id=str(uuid4()),
                    actor_id=actor.user_id,
                    action="product.create",
                    entity_type="product",
                    entity_id=product.product_id,
                    details={"category": product.category, "price_minor": price_minor},
                    using_db=connection,
                )
        except IntegrityError as exc:
            raise _error(409, "PRODUCT_EXISTS", "Product ID already exists") from exc
        return _product_payload(product)

    @router.patch("/admin/products/{product_id}", response_model=ProductResponse)
    async def admin_update_product(
        product_id: str,
        payload: ProductUpdateRequest,
        actor: User = Depends(admin_dependency),
    ):
        if product_id.startswith("custom-"):
            raise _error(404, "NOT_FOUND", "Product not found")
        changes = payload.model_dump(exclude_unset=True)
        async with in_transaction() as connection:
            product = (
                await Product.filter(product_id=product_id)
                .using_db(connection)
                .select_for_update()
                .first()
            )
            if product is None:
                raise _error(404, "NOT_FOUND", "Product not found")
            if payload.version != product.version:
                raise _error(409, "VERSION_CONFLICT", "Product version is stale")
            old = {
                "name": product.name,
                "category": product.category,
                "price_minor": product.price_minor,
                "is_active": product.is_active,
            }
            if (
                changes.get("category") is not None
                and changes["category"] not in CATALOG_CATEGORIES
            ):
                raise _error(422, "VALIDATION_ERROR", "Unknown product category")
            if changes.get("price") is not None:
                if parse_money(changes["price"]) < 4:
                    raise _error(
                        422,
                        "AMOUNT_TOO_SMALL",
                        "Product price must be at least four kopecks to create four positive installments.",
                    )
            for key, value in changes.items():
                if key == "version":
                    continue
                if key == "price" and value is not None:
                    product.price_minor = parse_money(value)
                elif value is not None or key == "description":
                    setattr(product, key, value.strip() if key == "name" else value)
            product.version += 1
            product.updated_at = datetime.now(UTC)
            await product.save(using_db=connection)
            await AuditLog.create(
                audit_id=str(uuid4()),
                actor_id=actor.user_id,
                action="product.update",
                entity_type="product",
                entity_id=product.product_id,
                details={
                    "old": old,
                    "new": {
                        "name": product.name,
                        "category": product.category,
                        "price_minor": product.price_minor,
                        "is_active": product.is_active,
                    },
                },
                using_db=connection,
            )
        return _product_payload(product)

    @router.get("/underwriting/me/limit")
    async def underwriting_limit(
        income: str | None = None,
        monthly_expenses: str | None = None,
        existing_obligations: str | None = None,
        user: User = Depends(synced_user),
    ):
        supplied_values = (income, monthly_expenses, existing_obligations)
        if any(value is not None for value in supplied_values) and not all(
            value is not None for value in supplied_values
        ):
            raise _error(
                422,
                "VALIDATION_ERROR",
                "Передайте все три поля профиля или ни одного.",
            )
        if all(value is None for value in supplied_values):
            profile, _ = await _resolve_profile(user.user_id, None)
        else:
            profile = _profile_minor(
                type(
                    "Profile",
                    (),
                    {
                        "income": income,
                        "monthly_expenses": monthly_expenses,
                        "existing_obligations": existing_obligations,
                    },
                )()
            )
        risk_profile = _risk_inputs(profile)
        blocked = await get_active_overdue(user.user_id)
        history = await get_history_kind(user.user_id)
        decision = calculate_limit_minor(
            **risk_profile,
            history=history,
            requested_amount_minor=1,
        ).to_dict()
        return {
            "disposable_income": format_money(decision["disposable_income_minor"]),
            "baseline_limit": format_money(decision["baseline_limit_minor"]),
            "available_limit": format_money(decision["approved_limit_minor"]),
            "blocked_by_overdue": blocked,
            "history_status": history,
            "history_multiplier": decision["history_multiplier"],
            "engine_version": ENGINE_VERSION,
            "ruleset_version": RULESET_VERSION,
            "notice": ("Покупки временно недоступны. Сначала погаси просроченный платёж."
                       if blocked else "Учебный расчёт по доходу, расходам и истории платежей."),
        }

    @router.post("/underwriting/me/limit")
    async def preview_limit(
        payload: SyntheticProfileInput,
        user: User = Depends(synced_user),
    ):
        """One-off preview without putting synthetic amounts into URL logs."""
        return await underwriting_limit(
            income=payload.income,
            monthly_expenses=payload.monthly_expenses,
            existing_obligations=payload.existing_obligations,
            user=user,
        )

    @router.post("/underwriting/applications", status_code=201)
    async def create_application(
        payload: UnderwritingApplicationRequest,
        idempotency_key: str | None = Header(default=None, min_length=1, max_length=128),
        user: User = Depends(synced_user),
    ):
        replay = None
        if idempotency_key is not None:
            if not idempotency_key.strip():
                raise _error(422, "VALIDATION_ERROR", "Empty Idempotency-Key")
            if not secret:
                raise _error(503, "AUTH_UNAVAILABLE", "Authentication unavailable")
            request_id = hashlib.sha256(f"{user.user_id}:{idempotency_key}".encode()).hexdigest()
            fingerprint = hmac.new(
                secret.encode(), f"application:{request_id}:{payload.model_dump_json()}".encode(), "sha256"
            ).hexdigest()
            replay = (request_id, fingerprint)
            try:
                saved = await replay_application(*replay)
            except ValueError as exc:
                raise _error(409, "IDEMPOTENCY_CONFLICT", "Key reused with different data") from exc
            if saved is not None:
                return {**saved, "notice": DEMO_NOTICE}

        product = await Product.filter(product_id=payload.product_id).first()
        if product is None or (
            not product.is_active
            and not is_custom_product_owned_by(product.product_id, user.user_id)
        ):
            raise _error(404, "NOT_FOUND", "Product not found")
        if product.price_minor < 4:
            raise _error(422, "PRODUCT_INACTIVE", "Product price is invalid")

        consented_profile: dict[str, int] | None = None
        if payload.profile is not None:
            profile = _profile_minor(payload.profile)
            if payload.profile_storage_consent:
                consented_profile = profile
        else:
            profile, _ = await _resolve_profile(user.user_id, None)

        risk_profile = _risk_inputs(profile)
        history = await get_history_kind(user.user_id)
        risk_decision = calculate_limit_minor(
            **risk_profile,
            history=history,
            requested_amount_minor=product.price_minor,
        ).to_dict()
        today = (await timeline.business_now(user.user_id)).date()
        if payload.first_due_date is None and today > date.max - timedelta(days=7):
            raise _error(422, "VALIDATION_ERROR", "Payment plan exceeds the calendar range")
        first_due_date = payload.first_due_date or (today + timedelta(days=7))
        if first_due_date > date.max - timedelta(days=21):
            raise _error(422, "VALIDATION_ERROR", "Payment plan exceeds the calendar range")
        if first_due_date < today:
            raise _error(422, "VALIDATION_ERROR", "first_due_date cannot be in the past")

        explanation, explanation_mode = await explain_async(risk_decision)
        try:
            bundle = await create_application_bundle(
                user_id=user.user_id,
                product_id=product.product_id,
                price_minor=product.price_minor,
                risk_decision=risk_decision,
                history_kind=history,
                explanation=explanation,
                explanation_source=explanation_mode,
                first_due_date=first_due_date,
                consented_profile=consented_profile,
                replay=replay,
            )
        except ValueError as exc:
            if str(exc) == "idempotency_conflict":
                raise _error(409, "IDEMPOTENCY_CONFLICT", "Key reused with different data") from exc
            if str(exc) == "product_unavailable":
                raise _error(422, "PRODUCT_INACTIVE", "Product is no longer available") from exc
            raise
        return {**bundle, "notice": DEMO_NOTICE}

    @router.get("/underwriting/applications")
    async def list_applications(
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        user: User = Depends(synced_user),
    ):
        query = UnderwritingApplication.filter(user_id=user.user_id)
        total = await query.count()
        rows = await (
            query.order_by("-created_at", "-application_id")
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return {
            "items": await _application_payloads(rows),
            "page": page,
            "page_size": page_size,
            "total": total,
        }

    @router.get("/underwriting/applications/{application_id}")
    async def application_detail(
        application_id: str,
        user: User = Depends(synced_user),
    ):
        application = await UnderwritingApplication.filter(
            application_id=application_id,
            user_id=user.user_id,
        ).first()
        if application is None:
            raise _error(404, "NOT_FOUND", "Application not found")
        return (await _application_payloads([application]))[0]

    @router.delete("/underwriting/applications/{application_id}")
    async def delete_application(
        application_id: str,
        user: User = Depends(synced_user),
    ):
        async with in_transaction() as connection:
            application = (
                await UnderwritingApplication.filter(
                    application_id=application_id,
                    user_id=user.user_id,
                )
                .using_db(connection)
                .select_for_update()
                .first()
            )
            if application is None:
                raise _error(404, "NOT_FOUND", "Application not found")
            decision = (
                await UnderwritingDecision.filter(application_id=application_id)
                .using_db(connection)
                .first()
            )
            order = (
                await Order.filter(application_id=application_id)
                .using_db(connection)
                .first()
            )
            had_order = order is not None
            if order is not None:
                plan = (
                    await PaymentPlan.filter(order_id=order.order_id)
                    .using_db(connection)
                    .first()
                )
                installment_ids: list[str] = []
                if plan is not None:
                    installments = await Installment.filter(
                        plan_id=plan.plan_id
                    ).using_db(connection)
                    installment_ids = [item.installment_id for item in installments]
                    paid_status = any(
                        item.status in {"paid", "paid_late"} for item in installments
                    )
                    has_payment = bool(installment_ids) and await Payment.filter(
                        installment_id__in=installment_ids
                    ).using_db(connection).exists()
                    if paid_status or has_payment:
                        raise _error(
                            409,
                            "APPLICATION_HAS_PAYMENTS",
                            "Нельзя удалить заявку с оплаченными платежами.",
                        )
                    if any(item.status == "overdue" for item in installments):
                        raise _error(409, "OVERDUE_ACTIVE", "Сначала погасите просроченный платёж.")
                    if installment_ids:
                        await Reminder.filter(
                            installment_id__in=installment_ids
                        ).using_db(connection).delete()
                        await Installment.filter(plan_id=plan.plan_id).using_db(
                            connection
                        ).delete()
                    await plan.delete(using_db=connection)
                await order.delete(using_db=connection)
            replays = await ApplicationReplay.all().using_db(connection)
            for replay in replays:
                response = replay.response or {}
                saved_application = (
                    response.get("application") if isinstance(response, dict) else None
                )
                if (
                    isinstance(saved_application, dict)
                    and saved_application.get("application_id") == application_id
                ):
                    await replay.delete(using_db=connection)
            if decision is not None:
                await decision.delete(using_db=connection)
            await application.delete(using_db=connection)
            await AuditLog.create(
                audit_id=str(uuid4()),
                actor_id=user.user_id,
                action="application.delete",
                entity_type="underwriting_application",
                entity_id=application_id,
                details={
                    "had_order": had_order,
                    "decision": decision.decision if decision is not None else None,
                },
                using_db=connection,
            )
        return {"deleted": True, "application_id": application_id}

    @router.get("/orders")
    async def orders(
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        user: User = Depends(synced_user),
    ):
        query = Order.filter(user_id=user.user_id)
        total = await query.count()
        rows = await (
            query.order_by("-created_at", "-order_id")
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return {
            "items": await _order_payloads(rows),
            "page": page,
            "page_size": page_size,
            "total": total,
        }

    @router.get("/orders/{order_id}")
    async def order_detail(
        order_id: str,
        user: User = Depends(synced_user),
    ):
        order = await Order.filter(order_id=order_id, user_id=user.user_id).first()
        if order is None:
            raise _error(404, "NOT_FOUND", "Order not found")
        return (await _order_payloads([order]))[0]

    async def _owned_plan_response(plan_id: str, user_id: str):
        try:
            plan = await get_payment_plan_for_user(plan_id, user_id)
        except ResourceNotFound as exc:
            raise _error(404, "NOT_FOUND", str(exc)) from exc
        return _plan_response(plan)

    def _plan_response(plan: dict[str, Any]):
        return {
            "plan_id": plan["plan_id"],
            "order_id": plan["order_id"],
            "payments_count": plan["payments_count"],
            "interval_days": plan["interval_days"],
            "first_due_date": plan["first_due_date"],
            "status": plan["status"],
            "version": plan["version"],
            "installments": [
                {
                    "installment_id": item["installment_id"],
                    "sequence_no": item["sequence_no"],
                    "amount": format_money(int(item["amount_minor"])),
                    "due_date": item["due_date"],
                    "status": item["status"],
                    "paid_at": item["paid_at"],
                    "late_fee": "0.00",
                }
                for item in plan["installments"]
            ],
        }

    @router.get("/payment-plans")
    async def payment_plans(
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        user: User = Depends(synced_user),
    ):
        query = PaymentPlan.filter(user_id=user.user_id)
        total = await query.count()
        rows = await (
            query.order_by("-created_at", "-plan_id")
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        groups = await _group_installments(rows)
        return {
            "items": [
                _plan_response(payment_plan_payload(row, groups[row.plan_id])) for row in rows
            ],
            "page": page,
            "page_size": page_size,
            "total": total,
        }

    @router.get("/payment-plans/{plan_id}")
    async def payment_plan_detail(
        plan_id: str,
        user: User = Depends(synced_user),
    ):
        return await _owned_plan_response(plan_id, user.user_id)

    @router.patch("/payment-plans/{plan_id}/interval")
    async def update_payment_plan_interval(
        plan_id: str,
        payload: PaymentPlanIntervalRequest,
        user: User = Depends(synced_user),
    ):
        now = datetime.now(UTC)
        async with in_transaction() as connection:
            plan = (
                await PaymentPlan.filter(plan_id=plan_id, user_id=user.user_id)
                .using_db(connection)
                .select_for_update()
                .first()
            )
            if plan is None:
                raise _error(404, "NOT_FOUND", "Payment plan not found")
            if plan.version != payload.version:
                raise _error(409, "VERSION_CONFLICT", "Payment plan version is stale")
            if plan.status != "active":
                raise _error(409, "PLAN_NOT_ACTIVE", "Payment plan is not active")
            order = (
                await Order.filter(order_id=plan.order_id)
                .using_db(connection)
                .first()
            )
            if order is None or order.status != "active":
                raise _error(409, "PLAN_NOT_ACTIVE", "Payment plan is not active")
            installments = list(
                await Installment.filter(plan_id=plan.plan_id)
                .using_db(connection)
                .order_by("sequence_no")
            )
            if not installments:
                raise _error(
                    409, "INVALID_PAYMENT_PLAN", "Payment plan has no installments"
                )
            paid = [
                item
                for item in installments
                if item.status in {"paid", "paid_late"}
            ]
            unpaid = [
                item
                for item in installments
                if item.status not in {"paid", "paid_late"}
            ]
            if not unpaid:
                raise _error(409, "PLAN_NOT_ACTIVE", "Payment plan is completed")
            if any(item.status == "overdue" for item in unpaid):
                raise _error(409, "OVERDUE_ACTIVE", "Сначала погасите просроченный платёж.")
            if paid and paid[-1].sequence_no > unpaid[0].sequence_no:
                raise _error(409, "PAYMENT_ORDER", "Нельзя переносить взносы перед оплаченным.")
            anchor = max(item.due_date for item in paid) if paid else plan.first_due_date
            first_offset = int(bool(paid))
            if (date.max - anchor).days < payload.interval_days * (len(unpaid) - 1 + first_offset):
                raise _error(422, "VALIDATION_ERROR", "Payment plan exceeds the calendar range")
            due_dates = [
                anchor + timedelta(days=payload.interval_days * (index + first_offset))
                for index in range(len(unpaid))
            ]
            previous_interval = effective_plan_interval(plan, installments)
            business_today = (
                await timeline.business_now(user.user_id, connection)
            ).date()
            if due_dates[0] < business_today:
                raise _error(422, "INVALID_DUE_DATE", "Новый срок уже прошёл.")
            for item, new_due in zip(unpaid, due_dates):
                item.due_date = new_due
                item.version += 1
                item.updated_at = now
                await item.save(
                    using_db=connection,
                    update_fields=["due_date", "status", "version", "updated_at"],
                )
            await Reminder.filter(
                installment_id__in=[item.installment_id for item in unpaid],
                status="pending",
            ).using_db(connection).delete()
            plan.version += 1
            plan.updated_at = now
            await plan.save(
                using_db=connection,
                update_fields=["version", "updated_at"],
            )
            await AuditLog.create(
                audit_id=str(uuid4()),
                actor_id=user.user_id,
                action="payment_plan.interval",
                entity_type="payment_plan",
                entity_id=plan.plan_id,
                details={
                    "previous_interval_days": previous_interval,
                    "interval_days": payload.interval_days,
                    "updated_installments": len(unpaid),
                    "version": plan.version,
                    "due_dates": [item.due_date.isoformat() for item in installments],
                },
                using_db=connection,
            )
            await timeline.sync_schedule(user.user_id, connection)
        return await _owned_plan_response(plan_id, user.user_id)

    @router.get("/installments")
    async def installments(
        status_filter: str | None = Query(default=None, alias="status"),
        due_date: date | None = None,
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        user: User = Depends(synced_user),
    ):
        query = Installment.filter(plan__user_id=user.user_id).exclude(plan__order__status="cancelled")
        if status_filter:
            if status_filter not in {"pending", "paid", "overdue", "paid_late"}:
                raise _error(422, "VALIDATION_ERROR", "Unknown installment status")
            query = query.filter(status=status_filter)
        if due_date is not None:
            query = query.filter(due_date=due_date)
        total = await query.count()
        rows = await (
            query.order_by("due_date", "sequence_no", "installment_id")
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return {
            "items": [
                {
                    **_installment_payload(row),
                    "plan_id": row.plan_id,
                }
                for row in rows
            ],
            "page": page,
            "page_size": page_size,
            "total": total,
        }

    @router.post("/installments/{installment_id}/pay")
    async def pay(
        installment_id: str,
        idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=128),
        user: User = Depends(synced_user),
    ):
        if not idempotency_key.strip():
            raise _error(422, "VALIDATION_ERROR", "Empty Idempotency-Key")
        try:
            result = await pay_installment(
                user.user_id,
                installment_id,
                idempotency_key,
                source="manual",
                paid_at=await timeline.business_now(user.user_id),
            )
        except ResourceNotFound as exc:
            raise _error(404, "NOT_FOUND", str(exc)) from exc
        except InsufficientFunds as exc:
            raise _error(409, "INSUFFICIENT_FUNDS", str(exc)) from exc
        except DomainConflict as exc:
            raise _error(409, exc.code, str(exc)) from exc
        return {
            "payment_id": result["payment_id"],
            "installment_id": result["installment_id"],
            "principal": format_money(result["principal_minor"]),
            "fee": format_money(result["fee_minor"]),
            "installment_status": result["installment_status"],
            "wallet_balance": format_money(result["wallet_balance_minor"]),
            "already_processed": result["already_processed"],
            "notice": DEMO_NOTICE,
        }

    @router.get("/payments")
    async def payments(
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        user: User = Depends(current_user_dependency),
    ):
        query = Payment.filter(installment__plan__user_id=user.user_id)
        total = await query.count()
        rows = await (
            query.order_by("-paid_at", "-payment_id")
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return {
            "items": [
                {
                    "payment_id": row.payment_id,
                    "installment_id": row.installment_id,
                    "principal": format_money(row.principal_minor),
                    "fee": format_money(row.fee_minor),
                    "source": row.source,
                    "paid_at": row.paid_at,
                    "created_at": row.created_at,
                }
                for row in rows
            ],
            "page": page,
            "page_size": page_size,
            "total": total,
        }

    @router.get("/reminders")
    async def reminders(
        status_filter: str | None = Query(default=None, alias="status"),
        channel: str | None = None,
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        user: User = Depends(synced_user),
    ):
        query = Reminder.filter(user_id=user.user_id)
        if status_filter:
            if status_filter not in {"pending", "sent", "failed", "cancelled"}:
                raise _error(422, "VALIDATION_ERROR", "Unknown reminder status")
            query = query.filter(status=status_filter)
        if channel:
            if channel not in {"inapp", "telegram"}:
                raise _error(422, "VALIDATION_ERROR", "Unknown reminder channel")
            query = query.filter(channel=channel)
        total = await query.count()
        rows = await (
            query.order_by("-scheduled_for", "reminder_id")
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return {
            "items": [
                {
                    "reminder_id": row.reminder_id,
                    "installment_id": row.installment_id,
                    "kind": row.kind,
                    "channel": row.channel,
                    "scheduled_for": row.scheduled_for,
                    "sent_at": row.sent_at,
                    "status": row.status,
                    "message_text": row.message_text,
                    "template_id": row.template_id,
                }
                for row in rows
            ],
            "page": page,
            "page_size": page_size,
            "total": total,
        }

    @router.get("/reminders/{reminder_id}")
    async def reminder_detail(
        reminder_id: str,
        user: User = Depends(synced_user),
    ):
        row = await Reminder.filter(
            reminder_id=reminder_id,
            user_id=user.user_id,
        ).first()
        if row is None:
            raise _error(404, "NOT_FOUND", "Reminder not found")
        return {
            "reminder_id": row.reminder_id,
            "installment_id": row.installment_id,
            "kind": row.kind,
            "channel": row.channel,
            "scheduled_for": row.scheduled_for,
            "sent_at": row.sent_at,
            "status": row.status,
            "message_text": row.message_text,
            "template_id": row.template_id,
            "version": row.version,
        }


    @router.get("/admin/risk-rules")
    async def admin_risk_rules(actor: User = Depends(admin_dependency)):
        """Expose the current demo rules to administrators without write routes."""
        return {
            "engine_version": ENGINE_VERSION,
            "ruleset_version": RULESET_VERSION,
            "risk_rules": {
                "affordability_share": RISK_CONFIG_SNAPSHOT["affordability_share"],
                "maximum_limit": format_money(
                    RISK_CONFIG_SNAPSHOT["maximum_limit_minor"]
                ),
                "minimum_limit": format_money(
                    RISK_CONFIG_SNAPSHOT["minimum_limit_minor"]
                ),
                "rounding_step": format_money(
                    RISK_CONFIG_SNAPSHOT["rounding_minor"]
                ),
                "history_multipliers": dict(
                    RISK_CONFIG_SNAPSHOT["history_multipliers"]
                ),
            },
        }

    return router


LEGACY_CATALOGUE_DESCRIPTION = "Вымышленный товар для учебной демонстрации."


async def seed_catalogue() -> None:
    """Add missing catalogue rows and fill only untouched legacy descriptions."""
    from pathlib import Path

    catalogue_file = Path(__file__).resolve().parent / "data" / "products.json"
    products = json.loads(catalogue_file.read_text(encoding="utf-8"))
    for source in products:
        description = source.get("description") or LEGACY_CATALOGUE_DESCRIPTION
        product = await Product.filter(product_id=source["id"]).first()
        if product is None:
            await Product.create(
                product_id=source["id"],
                name=source["name"],
                description=description,
                category=source["category"],
                price_minor=int(source["price"]) * 100,
                is_active=True,
            )
            continue
        current = (product.description or "").strip()
        if (
            description != LEGACY_CATALOGUE_DESCRIPTION
            and current in {"", LEGACY_CATALOGUE_DESCRIPTION}
        ):
            await Product.filter(product_id=source["id"]).update(
                description=description, updated_at=datetime.now(UTC)
            )


__all__ = ["create_bnpl_router", "seed_catalogue"]
