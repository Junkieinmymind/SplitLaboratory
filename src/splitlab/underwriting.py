"""Transactional persistence for approved/rejected underwriting applications."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

from fastapi.encoders import jsonable_encoder
from tortoise.transactions import in_transaction

from splitlab.bnpl import split_amount_into_four
from splitlab.custom_products import is_custom_product_owned_by
from splitlab.money import format_money
from splitlab.timeline import sync_schedule
from splitlab.models import (
    ApplicationReplay,
    AuditLog,
    DemoProfile,
    Installment,
    Order,
    PaymentPlan,
    Product,
    UnderwritingApplication,
    UnderwritingDecision,
    User,
)

ENGINE_VERSION = "splitlab-risk-minor-v1"
RULESET_VERSION = 1
RISK_CONFIG_SNAPSHOT = {
    "affordability_share": "0.30",
    "maximum_limit_minor": 3_000_000,
    "minimum_limit_minor": 100_000,
    "rounding_minor": 10_000,
    "history_multipliers": {
        "on_time": "1.00",
        "no_history": "0.75",
        "late": "0.40",
    },
}


async def get_history_kind(user_id: str) -> str:
    """Derive historical multiplier only from completed backend payment facts."""
    if await Installment.filter(plan__user_id=user_id, status="paid_late").exists():
        return "late"
    if await Installment.filter(plan__user_id=user_id, status="paid").exists():
        return "on_time"
    return "no_history"


async def get_active_overdue(user_id: str, *, using_db=None) -> bool:
    """Check only the trusted overdue state; never infer overdue from due_date."""
    query = Installment.filter(plan__user_id=user_id, plan__order__status="active", status="overdue")
    if using_db is not None:
        query = query.using_db(using_db)
    return await query.exists()


async def replay_application(request_id: str, fingerprint: str, *, using_db=None):
    query = ApplicationReplay.filter(request_id=request_id)
    if using_db is not None:
        query = query.using_db(using_db)
    saved = await query.first()
    if saved is None:
        return None
    if saved.fingerprint != fingerprint:
        raise ValueError("idempotency_conflict")
    return saved.response


async def create_application_bundle(
    *,
    user_id: str,
    product_id: str,
    price_minor: int,
    risk_decision: dict[str, Any],
    history_kind: str,
    explanation: str,
    explanation_source: str,
    first_due_date: date,
    replay: tuple[str, str] | None = None,
    consented_profile: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Create application/decision and, only when approved, order/plan/installments.

    C5 active-overdue eligibility is checked again inside the same transaction
    that records the decision and possible purchase. Raw I/E/O values are saved
    only when an explicit, validated synthetic-profile opt-in is supplied.
    """
    async with in_transaction() as connection:
        user = (
            await User.filter(user_id=user_id, is_active=True)
            .using_db(connection)
            .first()
        )
        if user is None:
            raise ValueError("user_not_active")

        if replay:
            saved = await replay_application(*replay, using_db=connection)
            if saved is not None:
                return saved

        product = (
            await Product.filter(product_id=product_id)
            .using_db(connection)
            .first()
        )
        if product is None or product.price_minor != price_minor:
            raise ValueError("product_unavailable")
        if not product.is_active and not is_custom_product_owned_by(
            product.product_id, user_id
        ):
            raise ValueError("product_unavailable")

        if consented_profile is not None:
            profile = (
                await DemoProfile.filter(user_id=user_id)
                .using_db(connection)
                .first()
            )
            now = datetime.now(UTC)
            if profile is None:
                await DemoProfile.create(
                    profile_id=str(uuid4()),
                    user_id=user_id,
                    monthly_income_minor=consented_profile["income_minor"],
                    monthly_expenses_minor=consented_profile["expenses_minor"],
                    monthly_obligations_minor=consented_profile["obligations_minor"],
                    consent_granted_at=now,
                    using_db=connection,
                )
            else:
                profile.monthly_income_minor = consented_profile["income_minor"]
                profile.monthly_expenses_minor = consented_profile["expenses_minor"]
                profile.monthly_obligations_minor = consented_profile["obligations_minor"]
                profile.consent_granted_at = now
                profile.version += 1
                profile.updated_at = now
                await profile.save(
                    using_db=connection,
                    update_fields=[
                        "monthly_income_minor",
                        "monthly_expenses_minor",
                        "monthly_obligations_minor",
                        "consent_granted_at",
                        "version",
                        "updated_at",
                    ],
                )
            # Keep the profile editor's optimistic version valid across both write paths.
            user.version += 1
            user.updated_at = now
            await user.save(using_db=connection, update_fields=["version", "updated_at"])
            await AuditLog.create(
                audit_id=str(uuid4()),
                actor_id=user_id,
                action="profile.consent.granted",
                entity_type="demo_profile",
                entity_id=user_id,
                details={"profile_storage_consent": True, "source": "underwriting_application"},
                using_db=connection,
            )

        await sync_schedule(user_id, connection)
        active_overdue = await get_active_overdue(user_id, using_db=connection)
        approved = bool(risk_decision["approved"]) and not active_overdue
        reason_code = "OVERDUE_ACTIVE" if active_overdue else str(
            risk_decision["reason_code"]
        )
        explanation_text = (
            "Покупка пока недоступна, потому что по предыдущему заказу есть просроченный платёж."
            if active_overdue
            else explanation
        )
        source = "template" if active_overdue else explanation_source
        application_id = str(uuid4())
        decision_id = str(uuid4())

        application = await UnderwritingApplication.create(
            application_id=application_id,
            user_id=user_id,
            product_id=product_id,
            price_minor=price_minor,
            status="approved" if approved else "rejected",
            using_db=connection,
        )
        stored_history = "none" if history_kind == "no_history" else history_kind
        reasons = [
            {
                "code": reason_code,
                "params": {
                    "price_minor": price_minor,
                    "limit_minor": int(risk_decision["approved_limit_minor"]),
                },
            }
        ]
        public_reasons = [
            {
                "code": reason["code"],
                "params": {
                    "price": format_money(reason["params"]["price_minor"]),
                    "limit": format_money(reason["params"]["limit_minor"]),
                },
            }
            for reason in reasons
        ]
        await UnderwritingDecision.create(
            decision_id=decision_id,
            application_id=application_id,
            user_id=user_id,
            decision="approved" if approved else "rejected",
            limit_minor=int(risk_decision["approved_limit_minor"]),
            price_minor=price_minor,
            history_kind=stored_history,
            reasons=reasons,
            explanation=explanation_text,
            explanation_source="llm" if source in {"gigachat", "llm"} else "template",
            engine_version=ENGINE_VERSION,
            ruleset_version=RULESET_VERSION,
            risk_config_snapshot=RISK_CONFIG_SNAPSHOT,
            using_db=connection,
        )

        order_payload = None
        if approved:
            parts = split_amount_into_four(price_minor)
            order_id = str(uuid4())
            plan_id = str(uuid4())
            order = await Order.create(
                order_id=order_id,
                application_id=application_id,
                user_id=user_id,
                product_id=product_id,
                total_minor=price_minor,
                status="active",
                using_db=connection,
            )
            plan = await PaymentPlan.create(
                plan_id=plan_id,
                order_id=order_id,
                user_id=user_id,
                payments_count=4,
                interval_days=7,
                first_due_date=first_due_date,
                status="active",
                using_db=connection,
            )
            installment_rows = []
            for sequence_no, amount_minor in enumerate(parts, start=1):
                installment = await Installment.create(
                    installment_id=str(uuid4()),
                    plan_id=plan_id,
                    sequence_no=sequence_no,
                    amount_minor=amount_minor,
                    due_date=first_due_date + timedelta(days=7 * (sequence_no - 1)),
                    status="pending",
                    late_fee_minor=0,
                    using_db=connection,
                )
                installment_rows.append(
                    {
                        "installment_id": installment.installment_id,
                        "sequence_no": installment.sequence_no,
                        "amount": format_money(amount_minor),
                        "due_date": installment.due_date.isoformat(),
                        "status": installment.status,
                    }
                )
            order_payload = {
                "order_id": order.order_id,
                "status": order.status,
                "total": format_money(order.total_minor),
                "payment_plan": {
                    "plan_id": plan.plan_id,
                    "status": plan.status,
                    "payments_count": plan.payments_count,
                    "interval_days": plan.interval_days,
                    "first_due_date": plan.first_due_date.isoformat(),
                    "version": plan.version,
                    "installments": installment_rows,
                },
            }

            await sync_schedule(user_id, connection)

        result = {
            "application": {
                "application_id": application.application_id,
                "product_id": product_id,
                "price": format_money(price_minor),
                "status": application.status,
                "created_at": application.created_at,
            },
            "decision": {
                "decision_id": decision_id,
                "status": "approved" if approved else "rejected",
                "limit": format_money(int(risk_decision["approved_limit_minor"])),
                "reason_code": reason_code,
                "history_kind": history_kind,
                "engine_version": ENGINE_VERSION,
                "ruleset_version": RULESET_VERSION,
            },
            "reasons": public_reasons,
            "explanation": explanation_text,
            "explanation_source": "llm" if source in {"gigachat", "llm"} else "template",
            "product": {
                "product_id": product.product_id,
                "name": product.name,
                "description": product.description,
                "category": product.category,
                "price": format_money(product.price_minor),
                "is_active": product.is_active,
                "version": product.version,
            },
            "order": order_payload,
        }
        if replay:
            await ApplicationReplay.create(
                request_id=replay[0],
                fingerprint=replay[1],
                response=jsonable_encoder(result),
                using_db=connection,
            )
        return result


__all__ = [
    "ENGINE_VERSION",
    "RISK_CONFIG_SNAPSHOT",
    "RULESET_VERSION",
    "create_application_bundle",
    "get_active_overdue",
    "get_history_kind",
]
