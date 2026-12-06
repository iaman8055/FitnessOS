"""SaaS plans, gym subscriptions, entitlement overrides and platform billing (all global tables,
managed by platform code; gyms read their own rows filtered by the token's gym)."""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    Text,
    false,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin


class FeatureKind(StrEnum):
    BOOLEAN = "boolean"
    LIMIT = "limit"


class PlanStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    RETIRED = "retired"


class BillingInterval(StrEnum):
    MONTH = "month"
    QUARTER = "quarter"
    YEAR = "year"


class SubscriptionStatus(StrEnum):
    TRIALING = "trialing"
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


OPEN_STATUSES = (
    SubscriptionStatus.TRIALING,
    SubscriptionStatus.ACTIVE,
    SubscriptionStatus.PAST_DUE,
)


class InvoiceStatus(StrEnum):
    ISSUED = "issued"
    PAID = "paid"
    VOID = "void"


class PaymentMethod(StrEnum):
    BANK_TRANSFER = "bank_transfer"
    UPI = "upi"
    CARD = "card"
    CASH = "cash"
    CHEQUE = "cheque"
    OTHER = "other"


class Feature(Base):
    """Mirror of the feature catalog declared in code (synced by app.scripts.sync_catalog)."""

    __tablename__ = "features"
    __table_args__ = (CheckConstraint("kind IN ('boolean', 'limit')", name="kind"),)

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(32))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class SaasPlan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "saas_plans"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'active', 'retired')", name="status"),
        CheckConstraint("trial_days BETWEEN 0 AND 90", name="trial_days"),
        CheckConstraint("code ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="code_format"),
    )

    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=PlanStatus.DRAFT, server_default=PlanStatus.DRAFT
    )
    trial_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=14, server_default="14"
    )
    is_public: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class SaasPlanPrice(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Prices are never edited in place: deactivate and add a new one, so history is kept."""

    __tablename__ = "saas_plan_prices"
    __table_args__ = (
        CheckConstraint("billing_interval IN ('month', 'quarter', 'year')", name="interval"),
        CheckConstraint("amount_minor >= 0", name="amount_non_negative"),
        Index(
            "uq_saas_plan_prices_active",
            "plan_id",
            "billing_interval",
            "currency",
            unique=True,
            postgresql_where=text("active"),
        ),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("saas_plans.id", ondelete="CASCADE"), nullable=False
    )
    billing_interval: Mapped[str] = mapped_column(String(16), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )


class SaasPlanFeature(Base):
    __tablename__ = "saas_plan_features"
    __table_args__ = (
        PrimaryKeyConstraint("plan_id", "feature_key"),
        CheckConstraint("limit_value IS NULL OR limit_value >= 0", name="limit_non_negative"),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("saas_plans.id", ondelete="CASCADE"), nullable=False
    )
    feature_key: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("features.key", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Limit features only. NULL = unlimited.
    limit_value: Mapped[int | None] = mapped_column(Integer)


class GymSubscription(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "gym_subscriptions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('trialing', 'active', 'past_due', 'cancelled', 'expired')", name="status"
        ),
        Index(
            "uq_gym_subscriptions_open",
            "gym_id",
            unique=True,
            postgresql_where=text("status IN ('trialing', 'active', 'past_due')"),
        ),
    )

    gym_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("saas_plans.id", ondelete="RESTRICT"), nullable=False
    )
    price_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("saas_plan_prices.id", ondelete="RESTRICT")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    current_period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    past_due_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_at_period_end: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_ref: Mapped[str | None] = mapped_column(String(128))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class GymSubscriptionEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "gym_subscription_events"

    gym_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gym_subscriptions.id", ondelete="SET NULL")
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str | None] = mapped_column(String(16))
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class EntitlementOverride(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "gym_entitlement_overrides"
    __table_args__ = (
        CheckConstraint(
            "enabled IS NOT NULL OR limit_value IS NOT NULL OR unlimited", name="has_effect"
        ),
        CheckConstraint("limit_value IS NULL OR limit_value >= 0", name="limit_non_negative"),
        Index(
            "uq_gym_entitlement_overrides_active",
            "gym_id",
            "feature_key",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    gym_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    feature_key: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("features.key", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    enabled: Mapped[bool | None] = mapped_column(Boolean)
    # Limit overrides: a number, or ``unlimited=True``. Boolean overrides use ``enabled``.
    limit_value: Mapped[int | None] = mapped_column(Integer)
    unlimited: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class PlatformInvoice(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "platform_invoices"
    __table_args__ = (
        CheckConstraint("status IN ('issued', 'paid', 'void')", name="status"),
        CheckConstraint(
            "total_minor = subtotal_minor + tax_minor AND subtotal_minor >= 0 AND tax_minor >= 0",
            name="totals",
        ),
        Index("ix_platform_invoices_gym_id_issued_at", "gym_id", "issued_at"),
        Index("ix_platform_invoices_status_due_at", "status", "due_at"),
    )

    number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    gym_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False
    )
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gym_subscriptions.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=InvoiceStatus.ISSUED)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    subtotal_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tax_label: Mapped[str | None] = mapped_column(String(16))
    tax_rate_bp: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tax_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # [{"description": "...", "quantity": 1, "unit_amount_minor": 99900, "amount_minor": 99900}]
    line_items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    # Snapshot of the gym's billing identity at issue time (name, legal name, email).
    bill_to: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class PlatformPayment(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "platform_payments"
    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint(
            "method IN ('bank_transfer', 'upi', 'card', 'cash', 'cheque', 'other')", name="method"
        ),
        CheckConstraint("status IN ('recorded', 'void')", name="status"),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("platform_invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    gym_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gyms.id", ondelete="RESTRICT"), nullable=False
    )
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(128))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="recorded")
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
