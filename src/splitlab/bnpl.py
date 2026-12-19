"""Transactional domain services for the educational BNPL backend.

The API authenticates account owners before calling these transactional services.
All money values in this module are integer minor units (kopecks).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

from tortoise.transactions import in_transaction

from splitlab.timeline import close_alerts
from splitlab.models import (
    Installment,
    Order,
    Payment,
    PaymentPlan,
    Product,
    UnderwritingApplication,
    User,
    Wallet,
    WalletTransaction,
)

PAYMENT_COUNT = 4
PAYMENT_INTERVAL_DAYS = 7
COMPLETED_INSTALLMENT_STATES = frozenset({"paid", "paid_late"})
PAYABLE_INSTALLMENT_STATES = frozenset({"pending", "overdue"})
WALLET_TRANSACTION_KINDS = frozenset(
    {"seed_grant", "topup", "payment", "late_fee", "refund"}
)


class BNPLServiceError(Exception):
    """Expected domain error with a stable machine-readable code."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class ResourceNotFound(BNPLServiceError):
    def __init__(self) -> None:
        super().__init__("not_found", "Resource not found", 404)


class DomainConflict(BNPLServiceError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(code, message, 409)


class InsufficientFunds(BNPLServiceError):
    def __init__(self) -> None:
        super().__init__(
            "INSUFFICIENT_FUNDS",
            "The virtual wallet does not contain enough funds",
            409,
        )


def split_amount_into_four(total_minor: int) -> list[int]:
    """Split an amount into four positive integer parts without losing a kopeck."""
    if type(total_minor) is not int or total_minor < PAYMENT_COUNT:
        raise ValueError("total_minor must be an integer of at least four kopecks")

    base = total_minor // PAYMENT_COUNT
    parts = [base, base, base, total_minor - (base * 3)]
    if any(part <= 0 for part in parts) or sum(parts) != total_minor:
        raise ValueError("The amount cannot be split into four positive installments")
    return parts


def _validate_idempotency_key(value: str) -> str:
    if type(value) is not str or not value.strip() or len(value) > 128:
        raise ValueError("idempotency_key must be a non-empty string up to 128 chars")
    return value


def _transaction_payload(item: WalletTransaction) -> dict[str, Any]:
    return {
        "tx_id": item.tx_id,
        "kind": item.kind,
        "amount_minor": item.amount_minor,
        "related_type": item.related_type,
        "related_id": item.related_id,
        "created_at": item.created_at,
    }


def _installment_payload(item: Installment) -> dict[str, Any]:
    return {
        "installment_id": item.installment_id,
        "sequence_no": item.sequence_no,
        "amount_minor": item.amount_minor,
        "due_date": item.due_date.isoformat(),
        "status": item.status,
        "paid_at": item.paid_at,
    }


async def create_wallet(user_id: str) -> dict[str, Any]:
    """Create one empty virtual wallet for an existing user, idempotently."""
    async with in_transaction() as connection:
        user = await User.filter(user_id=user_id).using_db(connection).first()
        if user is None or not user.is_active:
            raise ResourceNotFound()

        wallet = await Wallet.filter(user_id=user_id).using_db(connection).first()
        if wallet is None:
            wallet = await Wallet.create(
                wallet_id=str(uuid4()),
                user_id=user_id,
                balance_minor=0,
                using_db=connection,
            )

    return {
        "wallet_id": wallet.wallet_id,
        "balance_minor": wallet.balance_minor,
        "version": wallet.version,
    }


async def get_wallet(user_id: str) -> dict[str, Any]:
    """Return only the current user's own virtual wallet."""
    wallet = await Wallet.filter(user_id=user_id).first()
    if wallet is None:
        raise ResourceNotFound()
    return {
        "wallet_id": wallet.wallet_id,
        "balance_minor": wallet.balance_minor,
        "version": wallet.version,
    }


async def top_up_wallet(
    user_id: str,
    amount_minor: int,
    idempotency_key: str,
    *,
    max_amount_minor: int,
) -> dict[str, Any]:
    """Credit a virtual wallet and append a matching ledger entry atomically."""
    if type(amount_minor) is not int or amount_minor <= 0:
        raise ValueError("amount_minor must be a positive integer")
    if type(max_amount_minor) is not int or max_amount_minor <= 0:
        raise ValueError("max_amount_minor must be a positive integer")
    if amount_minor > max_amount_minor:
        raise BNPLServiceError(
            "TOPUP_LIMIT_EXCEEDED",
            "The requested demo top-up exceeds the configured maximum",
            422,
        )
    key = _validate_idempotency_key(idempotency_key)

    async with in_transaction() as connection:
        wallet = (
            await Wallet.filter(user_id=user_id)
            .using_db(connection)
            .select_for_update()
            .first()
        )
        if wallet is None:
            raise ResourceNotFound()

        existing = (
            await WalletTransaction.filter(idempotency_key=key)
            .using_db(connection)
            .first()
        )
        if existing is not None:
            if (
                existing.wallet_id != wallet.wallet_id
                or existing.kind != "topup"
                or existing.amount_minor != amount_minor
            ):
                raise DomainConflict(
                    "IDEMPOTENCY_CONFLICT",
                    "The idempotency key was already used for a different operation",
                )
            return {
                "wallet_id": wallet.wallet_id,
                "balance_minor": wallet.balance_minor,
                "version": wallet.version,
                "transaction": _transaction_payload(existing),
                "already_processed": True,
            }

        wallet.balance_minor += amount_minor
        wallet.version += 1
        wallet.updated_at = datetime.now(UTC)
        await wallet.save(
            using_db=connection,
            update_fields=["balance_minor", "version", "updated_at"],
        )
        transaction = await WalletTransaction.create(
            tx_id=str(uuid4()),
            wallet_id=wallet.wallet_id,
            kind="topup",
            amount_minor=amount_minor,
            related_type="topup",
            related_id=key,
            idempotency_key=key,
            using_db=connection,
        )

    return {
        "wallet_id": wallet.wallet_id,
        "balance_minor": wallet.balance_minor,
        "version": wallet.version,
        "transaction": _transaction_payload(transaction),
        "already_processed": False,
    }


async def create_order_from_approved_application(
    application_id: str,
    first_due_date: date,
) -> dict[str, Any]:
    """Create one order and four weekly installments from an approved application."""
    if not isinstance(first_due_date, date):
        raise ValueError("first_due_date must be a date")

    async with in_transaction() as connection:
        application = (
            await UnderwritingApplication.filter(application_id=application_id)
            .using_db(connection)
            .first()
        )
        if application is None:
            raise ResourceNotFound()

        existing_order = (
            await Order.filter(application_id=application_id)
            .using_db(connection)
            .first()
        )
        if existing_order is not None:
            plan = (
                await PaymentPlan.filter(order_id=existing_order.order_id)
                .using_db(connection)
                .first()
            )
            if plan is None:
                raise BNPLServiceError(
                    "INCOMPLETE_PAYMENT_PLAN",
                    "An existing order has no payment plan",
                    500,
                )
            installments = (
                await Installment.filter(plan_id=plan.plan_id)
                .using_db(connection)
                .order_by("sequence_no")
            )
            return {
                "order_id": existing_order.order_id,
                "application_id": existing_order.application_id,
                "total_minor": existing_order.total_minor,
                "order_status": existing_order.status,
                "plan_id": plan.plan_id,
                "plan_status": plan.status,
                "installments": [_installment_payload(item) for item in installments],
                "already_processed": True,
            }

        if application.status != "approved":
            raise DomainConflict(
                "APPLICATION_NOT_APPROVED",
                "An order can only be created from an approved application",
            )
        if application.price_minor < PAYMENT_COUNT:
            raise BNPLServiceError(
                "AMOUNT_TOO_SMALL",
                "The order amount must be at least four kopecks",
                422,
            )

        product = (
            await Product.filter(product_id=application.product_id)
            .using_db(connection)
            .first()
        )
        if product is None:
            raise ResourceNotFound()

        parts = split_amount_into_four(application.price_minor)
        order_id = str(uuid4())
        plan_id = str(uuid4())

        order = await Order.create(
            order_id=order_id,
            application_id=application.application_id,
            user_id=application.user_id,
            product_id=application.product_id,
            total_minor=application.price_minor,
            status="active",
            using_db=connection,
        )
        plan = await PaymentPlan.create(
            plan_id=plan_id,
            order_id=order.order_id,
            user_id=application.user_id,
            payments_count=PAYMENT_COUNT,
            interval_days=PAYMENT_INTERVAL_DAYS,
            first_due_date=first_due_date,
            status="active",
            using_db=connection,
        )

        installments: list[Installment] = []
        for sequence_no, amount_minor in enumerate(parts, start=1):
            item = await Installment.create(
                installment_id=str(uuid4()),
                plan_id=plan.plan_id,
                sequence_no=sequence_no,
                amount_minor=amount_minor,
                due_date=first_due_date
                + timedelta(days=PAYMENT_INTERVAL_DAYS * (sequence_no - 1)),
                status="pending",
                late_fee_minor=0,
                using_db=connection,
            )
            installments.append(item)

    return {
        "order_id": order.order_id,
        "application_id": order.application_id,
        "total_minor": order.total_minor,
        "order_status": order.status,
        "plan_id": plan.plan_id,
        "plan_status": plan.status,
        "installments": [_installment_payload(item) for item in installments],
        "already_processed": False,
    }


async def pay_installment(
    user_id: str,
    installment_id: str,
    idempotency_key: str,
    *,
    paid_at: datetime | None = None,
    source: str = "manual",
) -> dict[str, Any]:
    """Pay an owned installment from the virtual wallet in one DB transaction.

    The amount is read from the persisted installment. The client cannot choose
    an amount or fee. An installment already marked overdue becomes paid_late;
    the service does not infer lateness from the machine's wall clock.
    """
    key = _validate_idempotency_key(idempotency_key)
    if source not in {"manual", "simulated"}:
        raise ValueError("source must be 'manual' or 'simulated'")
    payment_time = paid_at or datetime.now(UTC)
    if payment_time.tzinfo is None or payment_time.utcoffset() is None:
        raise ValueError("paid_at must be timezone-aware")
    payment_time = payment_time.astimezone(UTC)

    async with in_transaction() as connection:
        installment = (
            await Installment.filter(installment_id=installment_id)
            .using_db(connection)
            .first()
        )
        if installment is None:
            raise ResourceNotFound()

        plan = (
            await PaymentPlan.filter(plan_id=installment.plan_id)
            .using_db(connection)
            .first()
        )
        if plan is None:
            raise ResourceNotFound()
        order = (
            await Order.filter(order_id=plan.order_id)
            .using_db(connection)
            .first()
        )
        if order is None or order.user_id != user_id:
            # Do not reveal whether another user's installment exists.
            raise ResourceNotFound()

        existing_payment = (
            await Payment.filter(idempotency_key=key)
            .using_db(connection)
            .first()
        )
        if existing_payment is not None:
            if existing_payment.installment_id != installment_id:
                raise DomainConflict(
                    "IDEMPOTENCY_CONFLICT",
                    "The idempotency key was already used for another payment",
                )
            wallet = (
                await Wallet.filter(user_id=user_id).using_db(connection).first()
            )
            if wallet is None:
                raise ResourceNotFound()
            return {
                "payment_id": existing_payment.payment_id,
                "installment_id": installment_id,
                "principal_minor": existing_payment.principal_minor,
                "fee_minor": existing_payment.fee_minor,
                "installment_status": installment.status,
                "wallet_balance_minor": wallet.balance_minor,
                "already_processed": True,
            }

        existing_ledger = (
            await WalletTransaction.filter(idempotency_key=key)
            .using_db(connection)
            .first()
        )
        if existing_ledger is not None:
            raise DomainConflict(
                "IDEMPOTENCY_CONFLICT",
                "The idempotency key was already used for another operation",
            )

        existing_installment_payment = (
            await Payment.filter(installment_id=installment_id)
            .using_db(connection)
            .first()
        )
        if existing_installment_payment is not None:
            raise DomainConflict(
                "INSTALLMENT_ALREADY_PAID",
                "This installment already has a payment",
            )
        if order.status != "active" or plan.status != "active":
            raise DomainConflict("INSTALLMENT_NOT_PAYABLE", "The order or plan is inactive")
        if installment.status not in PAYABLE_INSTALLMENT_STATES:
            raise DomainConflict(
                "INSTALLMENT_NOT_PAYABLE",
                "The installment is not in a payable state",
            )

        wallet = (
            await Wallet.filter(user_id=user_id)
            .using_db(connection)
            .select_for_update()
            .first()
        )
        if wallet is None:
            raise ResourceNotFound()
        if wallet.balance_minor < installment.amount_minor:
            raise InsufficientFunds()

        payment_id = str(uuid4())
        next_installment_status = (
            "paid_late" if installment.status == "overdue" else "paid"
        )

        payment = await Payment.create(
            payment_id=payment_id,
            installment_id=installment.installment_id,
            principal_minor=installment.amount_minor,
            fee_minor=0,
            source=source,
            idempotency_key=key,
            paid_at=payment_time,
            using_db=connection,
        )
        await WalletTransaction.create(
            tx_id=str(uuid4()),
            wallet_id=wallet.wallet_id,
            kind="payment",
            amount_minor=-installment.amount_minor,
            related_type="payment",
            related_id=payment.payment_id,
            idempotency_key=key,
            using_db=connection,
        )

        wallet.balance_minor -= installment.amount_minor
        wallet.version += 1
        recorded_at = datetime.now(UTC)
        wallet.updated_at = recorded_at
        await wallet.save(
            using_db=connection,
            update_fields=["balance_minor", "version", "updated_at"],
        )

        installment.status = next_installment_status
        installment.paid_at = payment_time
        installment.version += 1
        installment.updated_at = recorded_at
        await installment.save(
            using_db=connection,
            update_fields=["status", "paid_at", "version", "updated_at"],
        )

        await close_alerts(installment_id, connection)
        all_installments = (
            await Installment.filter(plan_id=plan.plan_id)
            .using_db(connection)
            .all()
        )
        if (
            len(all_installments) == PAYMENT_COUNT
            and all(item.status in COMPLETED_INSTALLMENT_STATES for item in all_installments)
        ):
            plan.status = "completed"
            plan.version += 1
            plan.updated_at = recorded_at
            await plan.save(
                using_db=connection,
                update_fields=["status", "version", "updated_at"],
            )
            order.status = "completed"
            order.version += 1
            order.updated_at = recorded_at
            await order.save(
                using_db=connection,
                update_fields=["status", "version", "updated_at"],
            )

    return {
        "payment_id": payment.payment_id,
        "installment_id": installment.installment_id,
        "principal_minor": payment.principal_minor,
        "fee_minor": payment.fee_minor,
        "installment_status": installment.status,
        "wallet_balance_minor": wallet.balance_minor,
        "already_processed": False,
    }


async def list_wallet_transactions(
    user_id: str,
    *,
    kind: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Return a paged ledger for the user's wallet only."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    if type(offset) is not int or offset < 0:
        raise ValueError("offset must be a non-negative integer")
    if kind is not None and kind not in WALLET_TRANSACTION_KINDS:
        raise ValueError("Unknown wallet transaction kind")

    wallet = await Wallet.filter(user_id=user_id).first()
    if wallet is None:
        raise ResourceNotFound()

    query = WalletTransaction.filter(wallet_id=wallet.wallet_id)
    if kind is not None:
        query = query.filter(kind=kind)
    items = await query.order_by("-created_at", "-tx_id").offset(offset).limit(limit)
    return [_transaction_payload(item) for item in items]


def effective_plan_interval(plan: PaymentPlan, installments: list[Installment]) -> int:
    """Derive payment spacing from persisted due dates.

    ``payment_plans.interval_days`` keeps the historical default because the
    frozen v1 table has a check constraint. Editable schedules are stored in the
    due dates, which are the source of truth for upcoming payments.
    """
    ordered = sorted(installments, key=lambda item: item.sequence_no)
    paid = [item for item in ordered if item.status in COMPLETED_INSTALLMENT_STATES]
    unpaid = [item for item in ordered if item.status not in COMPLETED_INSTALLMENT_STATES]
    if unpaid:
        anchor = max(item.due_date for item in paid) if paid else plan.first_due_date
        first_gap = (unpaid[0].due_date - anchor).days
        if first_gap > 0:
            return first_gap
        if len(unpaid) > 1:
            next_gap = (unpaid[1].due_date - unpaid[0].due_date).days
            if next_gap > 0:
                return next_gap
    # A completed plan may have been rescheduled after earlier payments.
    for previous, current in zip(reversed(ordered[:-1]), reversed(ordered)):
        gap = (current.due_date - previous.due_date).days
        if gap > 0:
            return gap
    return plan.interval_days


async def get_payment_plan_for_user(plan_id: str, user_id: str) -> dict[str, Any]:
    """Return a payment plan only to its owner."""
    plan = await PaymentPlan.filter(plan_id=plan_id, user_id=user_id).first()
    if plan is None:
        raise ResourceNotFound()
    installments = list(
        await Installment.filter(plan_id=plan.plan_id).order_by("sequence_no")
    )
    return payment_plan_payload(plan, installments)


def payment_plan_payload(plan: PaymentPlan, installments: list[Installment]) -> dict[str, Any]:
    """Serialize a plan and its installments in sequence order."""
    return {
        "plan_id": plan.plan_id,
        "order_id": plan.order_id,
        "payments_count": plan.payments_count,
        "interval_days": effective_plan_interval(plan, installments),
        "first_due_date": plan.first_due_date.isoformat(),
        "status": plan.status,
        "version": plan.version,
        "installments": [_installment_payload(item) for item in installments],
    }


async def assert_application_has_no_order(application_id: str) -> bool:
    """Small query helper used by service-level checks and operational diagnostics."""
    return not await Order.filter(application_id=application_id).exists()


__all__ = [
    "BNPLServiceError",
    "DomainConflict",
    "InsufficientFunds",
    "ResourceNotFound",
    "assert_application_has_no_order",
    "create_order_from_approved_application",
    "create_wallet",
    "effective_plan_interval",
    "get_payment_plan_for_user",
    "get_wallet",
    "list_wallet_transactions",
    "pay_installment",
    "payment_plan_payload",
    "split_amount_into_four",
    "top_up_wallet",
]
