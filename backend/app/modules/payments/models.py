"""Member payments with allocations to membership terms (partial payments, one payment covering
several terms). Payments are never deleted, only voided (DATABASE_DESIGN §1)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, CreatedAtMixin, TenantMixin, UUIDPrimaryKeyMixin


class Payment(UUIDPrimaryKeyMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        UniqueConstraint("gym_id", "receipt_no"),
        UniqueConstraint("gym_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["gym_id", "member_id"], ["members.gym_id", "members.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint(
            "method IN ('cash', 'upi', 'card', 'bank_transfer', 'cheque', 'other')", name="method"
        ),
        CheckConstraint("status IN ('recorded', 'void')", name="status"),
        Index("ix_payments_gym_id_paid_at", "gym_id", "paid_at"),
        Index("ix_payments_member_id", "gym_id", "member_id"),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(128))
    notes: Mapped[str | None] = mapped_column(Text)
    receipt_no: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="recorded")
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(Text)
    voided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class PaymentAllocation(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "payment_allocations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["gym_id", "payment_id"], ["payments.gym_id", "payments.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["gym_id", "subscription_id"],
            ["member_subscriptions.gym_id", "member_subscriptions.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        Index("ix_payment_allocations_payment_id", "payment_id"),
        Index("ix_payment_allocations_subscription_id", "subscription_id"),
    )

    payment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    subscription_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)


class GymSequence(TenantMixin, Base):
    """Per-gym counters (receipt numbers, member codes); incremented under row lock."""

    __tablename__ = "gym_sequences"
    __table_args__ = (PrimaryKeyConstraint("gym_id", "name"),)

    name: Mapped[str] = mapped_column(String(32), nullable=False)
    next_value: Mapped[int] = mapped_column(BigInteger, nullable=False, default=1)
