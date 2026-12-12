"""Integration checks for the transactional BNPL domain services."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from tortoise import Tortoise

from splitlab.bnpl import (
    BNPLServiceError,
    DomainConflict,
    InsufficientFunds,
    ResourceNotFound,
    assert_application_has_no_order,
    create_order_from_approved_application,
    create_wallet,
    get_payment_plan_for_user,
    get_wallet,
    list_wallet_transactions,
    pay_installment,
    split_amount_into_four,
    top_up_wallet,
)
from splitlab.db import build_tortoise_config
from splitlab.models import (
    Installment,
    Order,
    Payment,
    PaymentPlan,
    Product,
    UnderwritingApplication,
    User,
    WalletTransaction,
)


def test_split_uses_integer_minor_units_and_preserves_total() -> None:
    assert split_amount_into_four(999_501) == [249_875, 249_875, 249_875, 249_876]
    assert sum(split_amount_into_four(999_501)) == 999_501
    assert split_amount_into_four(4) == [1, 1, 1, 1]
    with pytest.raises(ValueError):
        split_amount_into_four(3)
    with pytest.raises(ValueError):
        split_amount_into_four(True)


def test_wallet_order_payment_flow_is_atomic_and_owner_scoped(tmp_path) -> None:
    async def scenario() -> None:
        await Tortoise.init(
            config=build_tortoise_config(tmp_path / "bnpl.sqlite3")
        )
        await Tortoise.generate_schemas(safe=True)
        try:
            owner_id = str(uuid4())
            other_user_id = str(uuid4())
            await User.create(
                user_id=owner_id,
                username="owner",
                password_hash="test-only-not-a-real-password-hash",
                role="user",
            )
            await User.create(
                user_id=other_user_id,
                username="other",
                password_hash="test-only-not-a-real-password-hash",
                role="user",
            )
            product = await Product.create(
                product_id="headphones",
                name="Demo headphones",
                description="Synthetic catalogue item",
                category="electronics",
                price_minor=999_501,
                is_active=True,
            )
            approved = await UnderwritingApplication.create(
                application_id=str(uuid4()),
                user_id=owner_id,
                product_id=product.product_id,
                price_minor=999_501,
                status="approved",
            )
            declined = await UnderwritingApplication.create(
                application_id=str(uuid4()),
                user_id=owner_id,
                product_id=product.product_id,
                price_minor=999_501,
                status="rejected",
            )

            wallet = await create_wallet(owner_id)
            assert wallet["balance_minor"] == 0
            assert wallet["version"] == 1
            assert await create_wallet(owner_id) == wallet

            low_topup = await top_up_wallet(
                owner_id,
                100_000,
                "topup-low",
                max_amount_minor=2_000_000,
            )
            assert low_topup["balance_minor"] == 100_000
            duplicate_topup = await top_up_wallet(
                owner_id,
                100_000,
                "topup-low",
                max_amount_minor=2_000_000,
            )
            assert duplicate_topup["already_processed"] is True
            assert duplicate_topup["balance_minor"] == 100_000
            assert await WalletTransaction.filter(kind="topup").count() == 1

            with pytest.raises(DomainConflict) as key_conflict:
                await top_up_wallet(
                    owner_id,
                    200_000,
                    "topup-low",
                    max_amount_minor=2_000_000,
                )
            assert key_conflict.value.code == "IDEMPOTENCY_CONFLICT"

            with pytest.raises(BNPLServiceError) as too_large:
                await top_up_wallet(
                    owner_id,
                    2_000_001,
                    "too-large",
                    max_amount_minor=2_000_000,
                )
            assert too_large.value.code == "TOPUP_LIMIT_EXCEEDED"

            with pytest.raises(DomainConflict) as rejected:
                await create_order_from_approved_application(
                    declined.application_id, date(2026, 12, 12)
                )
            assert rejected.value.code == "APPLICATION_NOT_APPROVED"
            assert await assert_application_has_no_order(declined.application_id)

            order_result = await create_order_from_approved_application(
                approved.application_id, date(2026, 12, 12)
            )
            assert order_result["total_minor"] == 999_501
            assert [item["amount_minor"] for item in order_result["installments"]] == [
                249_875,
                249_875,
                249_875,
                249_876,
            ]
            assert sum(item["amount_minor"] for item in order_result["installments"]) == 999_501
            assert [item["due_date"] for item in order_result["installments"]] == [
                "2026-12-12",
                "2026-12-19",
                "2026-12-26",
                "2027-01-02",
            ]

            # A user cannot read or pay another user's installment.
            first_installment_id = order_result["installments"][0]["installment_id"]
            with pytest.raises(ResourceNotFound):
                await pay_installment(
                    other_user_id, first_installment_id, "not-owner-payment"
                )

            # Insufficient funds must not create either a payment or a ledger debit.
            with pytest.raises(InsufficientFunds):
                await pay_installment(owner_id, first_installment_id, "pay-first")
            assert await Payment.all().count() == 0
            assert await WalletTransaction.filter(kind="payment").count() == 0
            assert (await get_wallet(owner_id))["balance_minor"] == 100_000

            # Credit enough to cover the four installments, then pay the plan.
            await top_up_wallet(
                owner_id,
                899_501,
                "topup-rest",
                max_amount_minor=2_000_000,
            )
            for index, installment in enumerate(order_result["installments"], start=1):
                payment = await pay_installment(
                    owner_id,
                    installment["installment_id"],
                    f"payment-{index}",
                    paid_at=datetime(2026, 12, 12, 10, 0, tzinfo=UTC),
                )
                assert payment["installment_status"] == "paid"
                assert payment["already_processed"] is False
                assert payment["fee_minor"] == 0

                if index == 1:
                    repeated = await pay_installment(
                        owner_id,
                        installment["installment_id"],
                        "payment-1",
                    )
                    assert repeated["already_processed"] is True
                    assert await Payment.all().count() == 1

            assert await Payment.all().count() == 4
            assert await WalletTransaction.filter(kind="payment").count() == 4
            assert (await get_wallet(owner_id))["balance_minor"] == 0

            transactions = await list_wallet_transactions(owner_id, limit=100)
            assert len(transactions) == 6
            assert sum(item["amount_minor"] for item in transactions) == 0

            plan = await get_payment_plan_for_user(
                order_result["plan_id"], owner_id
            )
            assert plan["status"] == "completed"
            assert [item["status"] for item in plan["installments"]] == ["paid"] * 4
            with pytest.raises(ResourceNotFound):
                await get_payment_plan_for_user(
                    order_result["plan_id"], other_user_id
                )

            order = await Order.get(order_id=order_result["order_id"])
            persisted_plan = await PaymentPlan.get(plan_id=order_result["plan_id"])
            persisted_installments = await Installment.filter(
                plan_id=persisted_plan.plan_id
            )
            assert order.status == "completed"
            assert len(persisted_installments) == 4
        finally:
            await Tortoise.close_connections()

    asyncio.run(scenario())
