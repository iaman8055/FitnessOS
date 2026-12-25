"""Invoice documents: everything needed to render, print and share one SaaS invoice.

Platform admins open any invoice and can email it to the gym's owner; gym owners open their own
(the link shared over WhatsApp points there)."""

import uuid
from datetime import datetime
from html import escape
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select

from app.core.clock import utcnow
from app.core.errors import NotFoundError, ValidationFailedError
from app.core.resources import Resources, get_resources
from app.integrations.email import templates as email_tpl
from app.integrations.email.base import OutgoingEmail, send_safely
from app.modules.audit import service as audit
from app.modules.auth.models import User
from app.modules.invitations.models import Invitation, InvitationStatus
from app.modules.subscriptions.models import PlatformInvoice, PlatformPayment
from app.modules.subscriptions.overview import invoices_with_paid
from app.modules.subscriptions.permissions import BILLING_READ
from app.modules.subscriptions.schemas import InvoiceOut
from app.modules.tenants.models import Branch, Gym, GymUser, GymUserKind
from app.schemas import StrictModel
from app.security.context import RequestContext, platform_admin, require_permission


class Party(BaseModel):
    name: str
    legal_name: str | None = None
    address: list[str] = Field(default_factory=list)
    tax_id: str | None = None
    email: str | None = None
    phone: str | None = None


class PaymentLine(BaseModel):
    amount_minor: int
    method: str
    reference: str | None
    received_at: datetime


class InvoiceDocumentOut(BaseModel):
    invoice: InvoiceOut
    seller: Party
    customer: Party
    timezone: str
    payments: list[PaymentLine]
    owner_name: str | None
    owner_email: str | None
    owner_phone: str | None
    # Where the gym's owner can open this invoice (used in shared messages).
    gym_url: str


class SendInvoiceEmail(StrictModel):
    to: EmailStr | None = Field(
        default=None, description="Defaults to the owner's email, then the gym's contact email"
    )


class SentOut(BaseModel):
    sent_to: str


async def load_document(
    res: Resources, invoice_id: uuid.UUID, *, gym_id: uuid.UUID | None = None
) -> InvoiceDocumentOut:
    now = utcnow()
    async with res.db.global_transaction() as s:
        rows, _ = await invoices_with_paid(s, [PlatformInvoice.id == invoice_id], limit=1)
        if not rows or (gym_id is not None and rows[0].invoice.gym_id != gym_id):
            raise NotFoundError("Invoice not found")
        inv = rows[0].invoice
        payments = list(
            await s.scalars(
                select(PlatformPayment)
                .where(PlatformPayment.invoice_id == inv.id, PlatformPayment.status == "recorded")
                .order_by(PlatformPayment.received_at)
            )
        )
    async with res.db.tenant_transaction(inv.gym_id) as s:
        gym = await s.get_one(Gym, inv.gym_id)
        branch = await s.scalar(
            select(Branch).where(Branch.gym_id == gym.id).order_by(Branch.created_at).limit(1)
        )
        owner = (
            await s.execute(
                select(User.full_name, User.email, User.phone)
                .join(GymUser, GymUser.user_id == User.id)
                .where(
                    GymUser.gym_id == gym.id,
                    GymUser.kind == GymUserKind.OWNER,
                    GymUser.status == "active",
                )
                .order_by(GymUser.created_at)
                .limit(1)
            )
        ).first()
        invited = None
        if owner is None or not owner[2]:
            invited = await s.scalar(
                select(Invitation)
                .where(Invitation.gym_id == gym.id, Invitation.kind == GymUserKind.OWNER)
                .order_by(
                    (Invitation.status == InvitationStatus.PENDING).desc(),
                    Invitation.created_at.desc(),
                )
                .limit(1)
            )
    owner_name = owner[0] if owner else (invited.full_name if invited else None)
    owner_email = owner[1] if owner else (invited.email if invited else None)
    owner_phone = (owner[2] if owner else None) or (invited.phone if invited else None)

    address = []
    if branch is not None:
        address = [
            line
            for line in (
                branch.address_line1,
                branch.address_line2,
                ", ".join(p for p in (branch.city, branch.state, branch.postal_code) if p),
            )
            if line
        ]
    st = res.settings
    seller_address = [x.strip() for x in st.billing_company_address.split("|") if x.strip()]
    return InvoiceDocumentOut(
        invoice=InvoiceOut.of(rows[0], now, gym.name),
        seller=Party(
            name=st.billing_company_name,
            address=seller_address,
            tax_id=st.billing_tax_id or None,
            email=st.billing_email or None,
        ),
        customer=Party(
            name=gym.name,
            legal_name=gym.legal_name,
            address=address,
            email=gym.contact_email,
            phone=gym.contact_phone or (branch.phone if branch else None),
        ),
        timezone=gym.timezone,
        payments=[
            PaymentLine(
                amount_minor=p.amount_minor,
                method=p.method,
                reference=p.reference,
                received_at=p.received_at,
            )
            for p in payments
        ],
        owner_name=owner_name,
        owner_email=owner_email,
        owner_phone=owner_phone,
        gym_url=f"{st.public_app_url.rstrip('/')}/gym/plan/invoices/{inv.id}",
    )


def money(minor: int, currency: str) -> str:
    symbol = {"INR": "₹", "USD": "$", "GBP": "£", "EUR": "€", "AED": "AED "}.get(currency)
    amount = f"{minor / 100:,.2f}"
    return f"{symbol}{amount}" if symbol else f"{currency} {amount}"


def invoice_email(doc: InvoiceDocumentOut, to: str) -> OutgoingEmail:
    i = doc.invoice
    zone = ZoneInfo(doc.timezone)
    due = i.due_at.astimezone(zone).strftime("%d %b %Y")
    issued = i.issued_at.astimezone(zone).strftime("%d %b %Y")
    period = (
        f"{i.period_start:%d %b %Y} to {i.period_end:%d %b %Y}"
        if i.period_start and i.period_end
        else "-"
    )
    balance = max(i.total_minor - i.paid_minor, 0)
    state = "Paid" if i.status == "paid" else ("Void" if i.status == "void" else "Due " + due)
    lines = "".join(
        f'<tr><td style="padding:10px 0;font-size:14px;border-bottom:1px solid #e3e5e0">'
        f"{escape(str(li.get('description', '')))}</td>"
        f'<td style="padding:10px 0;font-size:14px;text-align:right;'
        f'border-bottom:1px solid #e3e5e0">'
        f"{money(int(li.get('amount_minor', 0)), i.currency)}</td></tr>"
        for li in i.line_items
    )
    totals = [("Subtotal", i.subtotal_minor)]
    if i.tax_minor:
        totals.append((f"{i.tax_label or 'Tax'} ({i.tax_rate_bp / 100:g}%)", i.tax_minor))
    totals.append(("Total", i.total_minor))
    if i.paid_minor:
        totals.append(("Paid", i.paid_minor))
        totals.append(("Balance due", balance))
    total_rows = "".join(
        f'<tr><td style="padding:4px 0;font-size:14px;color:#5f6663">{label}</td>'
        f'<td style="padding:4px 0;font-size:14px;text-align:right;font-weight:'
        f'{"800" if label in ("Total", "Balance due") else "500"}">{money(v, i.currency)}</td></tr>'
        for label, v in totals
    )
    body = (
        email_tpl.paragraph(f"Hi {doc.owner_name or doc.customer.name},")
        + email_tpl.paragraph(
            f"Here is invoice {i.number} for your FitnessOS subscription. "
            + ("Thank you, it's paid." if i.status == "paid" else f"Please pay by {due}.")
        )
        + email_tpl.details(
            [
                email_tpl.Row("Invoice", i.number),
                email_tpl.Row("Issued", issued),
                email_tpl.Row("Billing period", period),
                email_tpl.Row("Amount", money(i.total_minor, i.currency)),
                email_tpl.Row("Status", state),
            ]
        )
        + '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="margin:8px 0 4px">{lines}</table>'
        + '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="margin:8px 0 0">{total_rows}</table>'
        + email_tpl.button("View invoice", doc.gym_url)
    )
    html = email_tpl.layout(
        title=f"Invoice {i.number}",
        preheader=f"{money(i.total_minor, i.currency)} · {state}",
        body=body,
        brand=doc.seller.name,
        footer=f"Questions about this invoice? Reply to {doc.seller.email}"
        if doc.seller.email
        else "Questions about this invoice? Reply to this email.",
    )
    text = (
        f"Hi {doc.owner_name or doc.customer.name},\n\n"
        f"Invoice {i.number} for your FitnessOS subscription.\n"
        f"Billing period: {period}\nAmount: {money(i.total_minor, i.currency)}\n"
        f"Status: {state}\n\nView it: {doc.gym_url}\n"
    )
    return OutgoingEmail(
        to=to,
        subject=f"Invoice {i.number} · {money(i.total_minor, i.currency)} · {state}",
        text=text,
        html=html,
        from_name=f"{doc.seller.name} Billing",
        reply_to=doc.seller.email or None,
    )


# --- routes -----------------------------------------------------------------------------------

platform_router = APIRouter(tags=["billing"])
gym_router = APIRouter(tags=["billing"])
Res = Annotated[Resources, Depends(get_resources)]


@platform_router.get("/invoices/{invoice_id}", response_model=InvoiceDocumentOut)
async def get_invoice(
    invoice_id: uuid.UUID,
    _: Annotated[RequestContext, Depends(platform_admin)],
    res: Res,
) -> InvoiceDocumentOut:
    return await load_document(res, invoice_id)


@platform_router.post("/invoices/{invoice_id}/send-email", response_model=SentOut)
async def send_invoice_email(
    invoice_id: uuid.UUID,
    body: SendInvoiceEmail,
    ctx: Annotated[RequestContext, Depends(platform_admin)],
    res: Res,
    background: BackgroundTasks,
) -> SentOut:
    doc = await load_document(res, invoice_id)
    to = str(body.to) if body.to else (doc.owner_email or doc.customer.email)
    if not to:
        raise ValidationFailedError("This gym has no owner or contact email", field="to")
    async with res.db.tenant_transaction(doc.invoice.gym_id) as s:
        await audit.record(
            s,
            "platform.invoice_shared",
            gym_id=doc.invoice.gym_id,
            actor_user_id=ctx.user_id,
            entity_type="platform_invoice",
            entity_id=invoice_id,
            changes={"channel": "email", "to": to},
            ip=ctx.ip,
        )
    background.add_task(send_safely, res.email, invoice_email(doc, to))
    return SentOut(sent_to=to)


@gym_router.get("/invoices/{invoice_id}", response_model=InvoiceDocumentOut)
async def my_invoice(
    invoice_id: uuid.UUID,
    ctx: Annotated[RequestContext, Depends(require_permission(BILLING_READ))],
    res: Res,
) -> InvoiceDocumentOut:
    return await load_document(res, invoice_id, gym_id=ctx.tenant_id)
