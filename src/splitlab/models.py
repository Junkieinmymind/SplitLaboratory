"""Tortoise ORM models for the SplitLab demo and BNPL domain."""

from tortoise import fields
from tortoise.migrations.constraints import CheckConstraint
from tortoise.models import Model


class DemoEvent(Model):
    """Aggregated demo event; raw financial application data is never stored."""

    id = fields.IntField(primary_key=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    event_type = fields.CharField(max_length=32)
    outcome = fields.CharField(max_length=32, default="")

    class Meta:
        table = "demo_events"
        ordering = ["id"]


class User(Model):
    """Local demo account. Roles and active state are read from the database."""

    user_id = fields.CharField(max_length=36, primary_key=True)
    username = fields.CharField(max_length=64, unique=True)
    password_hash = fields.CharField(max_length=255)
    role = fields.CharField(max_length=16, default="user")
    display_name = fields.CharField(max_length=80, null=True)
    is_active = fields.BooleanField(default=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    version = fields.IntField(default=1)

    class Meta:
        table = "users"
        constraints = [
            CheckConstraint(check="role IN ('user', 'admin')", name="chk_users_role")
        ]


class PersonalClock(Model):
    """One explicitly advanced UTC calendar date per account."""

    clock_id = fields.CharField(max_length=36, primary_key=True)
    user = fields.OneToOneField(
        "models.User", related_name="personal_clock", on_delete=fields.RESTRICT
    )
    today = fields.DateField()
    version = fields.IntField(default=1)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "personal_clocks_v1"


class DemoProfile(Model):
    """Synthetic affordability profile; persisted only after explicit consent."""

    profile_id = fields.CharField(max_length=36, primary_key=True)
    user = fields.OneToOneField(
        "models.User", related_name="demo_profile", on_delete=fields.RESTRICT
    )
    monthly_income_minor = fields.BigIntField()
    monthly_expenses_minor = fields.BigIntField()
    monthly_obligations_minor = fields.BigIntField()
    consent_granted_at = fields.DatetimeField()
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    version = fields.IntField(default=1)

    class Meta:
        table = "demo_profiles"
        constraints = [
            CheckConstraint(
                check=(
                    "monthly_income_minor >= 0 AND monthly_expenses_minor >= 0 "
                    "AND monthly_obligations_minor >= 0"
                ),
                name="chk_demo_profiles_nonnegative",
            )
        ]


class Product(Model):
    """Persisted snapshot source for fictional catalogue products."""

    product_id = fields.CharField(max_length=64, primary_key=True)
    name = fields.CharField(max_length=160)
    description = fields.TextField(null=True)
    category = fields.CharField(max_length=40)
    price_minor = fields.BigIntField()
    is_active = fields.BooleanField(default=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    version = fields.IntField(default=1)

    class Meta:
        table = "products"
        constraints = [
            CheckConstraint(check="price_minor > 0", name="chk_products_price_positive")
        ]


class UnderwritingApplication(Model):
    """Persisted result envelope for a user's demo purchase request."""

    application_id = fields.CharField(max_length=36, primary_key=True)
    user = fields.ForeignKeyField(
        "models.User", related_name="applications", on_delete=fields.RESTRICT
    )
    product = fields.ForeignKeyField(
        "models.Product", related_name="applications", on_delete=fields.RESTRICT
    )
    price_minor = fields.BigIntField()
    status = fields.CharField(max_length=16)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    version = fields.IntField(default=1)

    class Meta:
        table = "underwriting_applications"
        constraints = [
            CheckConstraint(
                check="price_minor > 0 AND status IN ('approved', 'rejected')",
                name="chk_applications_price_status",
            )
        ]


class UnderwritingDecision(Model):
    """Append-only, explainable snapshot of the deterministic Risk Engine result."""

    decision_id = fields.CharField(max_length=36, primary_key=True)
    application = fields.OneToOneField(
        "models.UnderwritingApplication",
        related_name="decision",
        on_delete=fields.RESTRICT,
    )
    user = fields.ForeignKeyField(
        "models.User", related_name="underwriting_decisions", on_delete=fields.RESTRICT
    )
    decision = fields.CharField(max_length=16)
    limit_minor = fields.BigIntField()
    price_minor = fields.BigIntField()
    history_kind = fields.CharField(max_length=16)
    reasons = fields.JSONField(default=list)
    explanation = fields.TextField()
    explanation_source = fields.CharField(max_length=16, default="template")
    engine_version = fields.CharField(max_length=32)
    ruleset_version = fields.IntField(default=1)
    risk_config_snapshot = fields.JSONField(default=dict)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "underwriting_decisions"
        constraints = [
            CheckConstraint(
                check=(
                    "decision IN ('approved', 'rejected') AND limit_minor >= 0 "
                    "AND price_minor > 0 AND history_kind IN ('none', 'on_time', 'late')"
                ),
                name="chk_underwriting_decision_values",
            )
        ]


class Order(Model):
    """A demo order created only from an approved application."""

    order_id = fields.CharField(max_length=36, primary_key=True)
    application = fields.OneToOneField(
        "models.UnderwritingApplication", related_name="order", on_delete=fields.RESTRICT
    )
    user = fields.ForeignKeyField(
        "models.User", related_name="orders", on_delete=fields.RESTRICT
    )
    product = fields.ForeignKeyField(
        "models.Product", related_name="orders", on_delete=fields.RESTRICT
    )
    total_minor = fields.BigIntField()
    status = fields.CharField(max_length=16, default="active")
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    version = fields.IntField(default=1)

    class Meta:
        table = "orders"
        constraints = [
            CheckConstraint(
                check="total_minor > 0 AND status IN ('active', 'completed', 'cancelled')",
                name="chk_orders_total_status",
            )
        ]


class PaymentPlan(Model):
    """Four weekly installments for a single demo order."""

    plan_id = fields.CharField(max_length=36, primary_key=True)
    order = fields.OneToOneField(
        "models.Order", related_name="payment_plan", on_delete=fields.RESTRICT
    )
    user = fields.ForeignKeyField(
        "models.User", related_name="payment_plans", on_delete=fields.RESTRICT
    )
    payments_count = fields.IntField(default=4)
    interval_days = fields.IntField(default=7)
    first_due_date = fields.DateField()
    status = fields.CharField(max_length=16, default="active")
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    version = fields.IntField(default=1)

    class Meta:
        table = "payment_plans"
        constraints = [
            CheckConstraint(
                check=(
                    "payments_count = 4 AND interval_days = 7 "
                    "AND status IN ('active', 'completed')"
                ),
                name="chk_payment_plans_terms",
            )
        ]


class Installment(Model):
    """One of four amounts due under a payment plan."""

    installment_id = fields.CharField(max_length=36, primary_key=True)
    plan = fields.ForeignKeyField(
        "models.PaymentPlan", related_name="installments", on_delete=fields.RESTRICT
    )
    sequence_no = fields.IntField()
    amount_minor = fields.BigIntField()
    due_date = fields.DateField()
    status = fields.CharField(max_length=16, default="pending")
    paid_at = fields.DatetimeField(null=True)
    late_fee_minor = fields.BigIntField(default=0)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    version = fields.IntField(default=1)

    class Meta:
        table = "installments"
        unique_together = (("plan", "sequence_no"),)
        ordering = ["sequence_no"]
        constraints = [
            CheckConstraint(
                check=(
                    "sequence_no BETWEEN 1 AND 4 AND amount_minor > 0 "
                    "AND late_fee_minor = 0 "
                    "AND status IN ('pending', 'paid', 'overdue', 'paid_late')"
                ),
                name="chk_installment_values",
            )
        ]


class Wallet(Model):
    """One non-negative virtual balance per local demo user."""

    wallet_id = fields.CharField(max_length=36, primary_key=True)
    user = fields.OneToOneField(
        "models.User", related_name="wallet", on_delete=fields.RESTRICT
    )
    balance_minor = fields.BigIntField(default=0)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    version = fields.IntField(default=1)

    class Meta:
        table = "wallets"
        constraints = [
            CheckConstraint(
                check="balance_minor >= 0", name="chk_wallet_balance_nonnegative"
            )
        ]


class WalletTransaction(Model):
    """Append-only virtual-wallet ledger entry."""

    tx_id = fields.CharField(max_length=36, primary_key=True)
    wallet = fields.ForeignKeyField(
        "models.Wallet", related_name="transactions", on_delete=fields.RESTRICT
    )
    kind = fields.CharField(max_length=16)
    amount_minor = fields.BigIntField()
    related_type = fields.CharField(max_length=24, null=True)
    related_id = fields.CharField(max_length=64, null=True)
    idempotency_key = fields.CharField(max_length=128, unique=True)
    comment = fields.CharField(max_length=200, null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "wallet_transactions"
        ordering = ["-created_at"]
        constraints = [
            CheckConstraint(
                check=(
                    "kind IN ('seed_grant', 'topup', 'payment', 'late_fee', 'refund') "
                    "AND amount_minor != 0"
                ),
                name="chk_wallet_transaction_values",
            )
        ]


class Payment(Model):
    """Append-only fact of a full installment repayment."""

    payment_id = fields.CharField(max_length=36, primary_key=True)
    installment = fields.OneToOneField(
        "models.Installment", related_name="payment", on_delete=fields.RESTRICT
    )
    principal_minor = fields.BigIntField()
    fee_minor = fields.BigIntField(default=0)
    source = fields.CharField(max_length=16, default="manual")
    idempotency_key = fields.CharField(max_length=128, unique=True)
    paid_at = fields.DatetimeField()
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "payments"
        constraints = [
            CheckConstraint(
                check=(
                    "principal_minor > 0 AND fee_minor = 0 "
                    "AND source IN ('manual', 'simulated')"
                ),
                name="chk_payment_values",
            )
        ]


class Reminder(Model):
    """Persisted, owner-scoped reminder draft; delivery is handled separately."""

    reminder_id = fields.CharField(max_length=36, primary_key=True)
    user = fields.ForeignKeyField(
        "models.User", related_name="reminders", on_delete=fields.RESTRICT
    )
    installment = fields.ForeignKeyField(
        "models.Installment", related_name="reminders", on_delete=fields.RESTRICT
    )
    kind = fields.CharField(max_length=16)
    channel = fields.CharField(max_length=16)
    scheduled_for = fields.DatetimeField()
    sent_at = fields.DatetimeField(null=True)
    status = fields.CharField(max_length=16, default="pending")
    message_text = fields.TextField()
    template_id = fields.CharField(max_length=64, null=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    version = fields.IntField(default=1)

    class Meta:
        table = "reminders"
        unique_together = (("installment", "kind", "channel"),)
        ordering = ["-scheduled_for"]
        constraints = [
            CheckConstraint(
                check=(
                    "kind IN ('upcoming', 'overdue') "
                    "AND channel IN ('inapp', 'telegram') "
                    "AND status IN ('pending', 'sent', 'failed', 'cancelled')"
                ),
                name="chk_reminder_values",
            )
        ]



class ApplicationReplay(Model):
    """Committed response for one user-scoped application request."""

    request_id = fields.CharField(max_length=64, primary_key=True)
    fingerprint = fields.CharField(max_length=64)
    response = fields.JSONField()

    class Meta:
        table = "application_replays"


class AuditLog(Model):
    """Append-only audit metadata for privileged account operations."""

    audit_id = fields.CharField(max_length=36, primary_key=True)
    actor = fields.ForeignKeyField(
        "models.User",
        related_name="audit_events",
        null=True,
        on_delete=fields.SET_NULL,
    )
    action = fields.CharField(max_length=64)
    entity_type = fields.CharField(max_length=32)
    entity_id = fields.CharField(max_length=64)
    details = fields.JSONField(default=dict)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "audit_log"
        ordering = ["-created_at"]


class TelegramLink(Model):
    """The bot account is pseudonymised. No Telegram profile or chat history."""

    identity = fields.CharField(max_length=64, primary_key=True)
    user = fields.OneToOneField("models.User", related_name="telegram_link", on_delete=fields.CASCADE)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "telegram_links"


class TelegramLaunch(Model):
    signature = fields.CharField(max_length=64, primary_key=True)
    used_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "telegram_launches"
