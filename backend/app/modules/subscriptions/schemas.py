import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.modules.subscriptions.catalog import BY_KEY
from app.modules.subscriptions.overview import InvoiceRow, SubscriptionOverview
from app.modules.subscriptions.plans import PlanBundle
from app.schemas import StrictModel

Interval = Literal["month", "quarter", "year"]


class FeatureOut(BaseModel):
    key: str
    name: str
    description: str
    kind: Literal["boolean", "limit"]
    unit: str | None


def catalog_out() -> list[FeatureOut]:
    return [
        FeatureOut(key=k, name=f.name, description=f.description, kind=f.kind.value, unit=f.unit)
        for k, f in BY_KEY.items()
    ]


class PriceOut(BaseModel):
    id: uuid.UUID
    billing_interval: Interval
    amount_minor: int
    currency: str
    active: bool
    created_at: datetime


class PlanFeatureOut(BaseModel):
    feature_key: str
    enabled: bool
    limit_value: int | None


class PlanOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    description: str | None
    status: Literal["draft", "active", "retired"]
    trial_days: int
    is_public: bool
    sort_order: int
    prices: list[PriceOut]
    features: list[PlanFeatureOut]
    subscribers: int

    @classmethod
    def of(cls, b: PlanBundle) -> "PlanOut":
        p = b.plan
        return cls(
            id=p.id,
            code=p.code,
            name=p.name,
            description=p.description,
            status=p.status,
            trial_days=p.trial_days,
            is_public=p.is_public,
            sort_order=p.sort_order,
            prices=[PriceOut.model_validate(x, from_attributes=True) for x in b.prices],
            features=[PlanFeatureOut.model_validate(f, from_attributes=True) for f in b.features],
            subscribers=b.subscribers,
        )


class PlanCreate(StrictModel):
    code: str = Field(min_length=2, max_length=32, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    name: str = Field(min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    trial_days: int = Field(default=14, ge=0, le=90)
    is_public: bool = True
    sort_order: int = Field(default=0, ge=0, le=1000)


class PlanUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    status: Literal["draft", "active", "retired"] | None = None
    trial_days: int | None = Field(default=None, ge=0, le=90)
    is_public: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1000)


class PlanFeaturesPut(StrictModel):
    features: list[PlanFeatureOut] = Field(max_length=100)


class PriceCreate(StrictModel):
    billing_interval: Interval
    amount_minor: int = Field(ge=0, le=100_000_000_00)
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")


class EntitlementOut(BaseModel):
    key: str
    enabled: bool
    limit: int | None
    used: int | None
    source: Literal["plan", "override", "none"]


class OverrideOut(BaseModel):
    id: uuid.UUID
    feature_key: str
    enabled: bool | None
    limit_value: int | None
    unlimited: bool
    reason: str
    expires_at: datetime | None
    created_at: datetime


class OverrideCreate(StrictModel):
    feature_key: str = Field(max_length=64)
    enabled: bool | None = None
    limit_value: int | None = Field(default=None, ge=0, le=10_000_000)
    unlimited: bool = False
    reason: str = Field(min_length=3, max_length=500)
    expires_at: datetime | None = None


class EventOut(BaseModel):
    id: uuid.UUID
    event_type: str
    from_status: str | None
    to_status: str | None
    data: dict[str, Any] | None
    created_at: datetime


class InvoiceOut(BaseModel):
    id: uuid.UUID
    number: str
    gym_id: uuid.UUID
    gym_name: str | None = None
    status: Literal["issued", "paid", "void"]
    overdue: bool
    currency: str
    subtotal_minor: int
    tax_label: str | None
    tax_rate_bp: int
    tax_minor: int
    total_minor: int
    paid_minor: int
    line_items: list[dict[str, Any]]
    bill_to: dict[str, Any]
    period_start: date | None
    period_end: date | None
    issued_at: datetime
    due_at: datetime
    paid_at: datetime | None
    void_reason: str | None

    @classmethod
    def of(cls, row: InvoiceRow, now: datetime, gym_name: str | None = None) -> "InvoiceOut":
        i = row.invoice
        return cls(
            id=i.id,
            number=i.number,
            gym_id=i.gym_id,
            gym_name=gym_name,
            status=i.status,
            overdue=i.status == "issued" and i.due_at <= now,
            currency=i.currency,
            subtotal_minor=i.subtotal_minor,
            tax_label=i.tax_label,
            tax_rate_bp=i.tax_rate_bp,
            tax_minor=i.tax_minor,
            total_minor=i.total_minor,
            paid_minor=row.paid_minor,
            line_items=i.line_items,
            bill_to=i.bill_to,
            period_start=i.period_start,
            period_end=i.period_end,
            issued_at=i.issued_at,
            due_at=i.due_at,
            paid_at=i.paid_at,
            void_reason=i.void_reason,
        )


class SubscriptionOut(BaseModel):
    id: uuid.UUID
    status: Literal["trialing", "active", "past_due", "cancelled", "expired"]
    plan_id: uuid.UUID
    plan_code: str
    plan_name: str
    price: PriceOut | None
    trial_ends_at: datetime | None
    current_period_start: datetime | None
    current_period_end: datetime | None
    past_due_since: datetime | None
    cancel_at_period_end: bool
    ended_at: datetime | None


class SubscriptionOverviewOut(BaseModel):
    subscription: SubscriptionOut | None
    entitlements: list[EntitlementOut]
    overrides: list[OverrideOut]
    events: list[EventOut]
    invoices: list[InvoiceOut]

    @classmethod
    def of(cls, o: SubscriptionOverview, now: datetime) -> "SubscriptionOverviewOut":
        sub = o.subscription
        return cls(
            subscription=(
                SubscriptionOut(
                    id=sub.id,
                    status=sub.status,
                    plan_id=sub.plan_id,
                    plan_code=o.plan.code if o.plan else "",
                    plan_name=o.plan.name if o.plan else "",
                    price=PriceOut.model_validate(o.price, from_attributes=True)
                    if o.price
                    else None,
                    trial_ends_at=sub.trial_ends_at,
                    current_period_start=sub.current_period_start,
                    current_period_end=sub.current_period_end,
                    past_due_since=sub.past_due_since,
                    cancel_at_period_end=sub.cancel_at_period_end,
                    ended_at=sub.ended_at,
                )
                if sub
                else None
            ),
            entitlements=[
                EntitlementOut(
                    key=e.key,
                    enabled=e.enabled,
                    limit=e.limit,
                    used=o.usage.get(e.key),
                    source=e.source,
                )
                for e in o.entitlements.items.values()
            ],
            overrides=[OverrideOut.model_validate(x, from_attributes=True) for x in o.overrides],
            events=[EventOut.model_validate(x, from_attributes=True) for x in o.events],
            invoices=[InvoiceOut.of(r, now) for r in o.invoices],
        )


class AssignPlan(StrictModel):
    plan_id: uuid.UUID
    price_id: uuid.UUID | None = None
    start_trial: bool = False


class CancelSubscription(StrictModel):
    at_period_end: bool = True
    reason: str = Field(min_length=3, max_length=500)


class PaymentCreate(StrictModel):
    amount_minor: int = Field(gt=0)
    method: Literal["bank_transfer", "upi", "card", "cash", "cheque", "other"]
    reference: str | None = Field(default=None, max_length=128)
    received_at: datetime | None = None


class VoidInvoice(StrictModel):
    reason: str = Field(min_length=3, max_length=500)


class LifecycleOut(BaseModel):
    trials_converted: int
    trials_expired: int
    renewed: int
    cancelled: int
    past_due: int
    expired: int
    errors: list[str]
