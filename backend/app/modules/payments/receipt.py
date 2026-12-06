"""PDF payment receipts (ReportLab, built-in Helvetica: no font files to ship)."""

import io
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from reportlab.lib.pagesizes import A5
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas


@dataclass(frozen=True, slots=True)
class ReceiptData:
    gym_name: str
    gym_legal_name: str | None
    gym_contact: str | None
    timezone: str
    receipt_no: str
    paid_at: datetime
    member_name: str
    member_code: str
    method: str
    reference: str | None
    currency: str
    amount_minor: int
    lines: list[tuple[str, int]]  # (description, amount_minor)
    voided: bool


def _money(minor: int, currency: str) -> str:
    # Built-in PDF fonts lack the rupee glyph, so use the ISO code.
    return f"{currency} {minor / 100:,.2f}"


def render_receipt(r: ReceiptData) -> bytes:
    buf = io.BytesIO()
    width, height = A5
    c = canvas.Canvas(buf, pagesize=A5)
    c.setTitle(f"Receipt {r.receipt_no}")
    x, y = 15 * mm, height - 18 * mm

    c.setFont("Helvetica-Bold", 15)
    c.drawString(x, y, r.gym_name)
    c.setFont("Helvetica", 8.5)
    if r.gym_legal_name:
        y -= 5 * mm
        c.drawString(x, y, r.gym_legal_name)
    if r.gym_contact:
        y -= 4.5 * mm
        c.drawString(x, y, r.gym_contact)

    y -= 11 * mm
    c.setFont("Helvetica-Bold", 12)
    c.drawString(x, y, "Payment receipt")
    c.setFont("Helvetica", 9)
    c.drawRightString(width - x, y, r.receipt_no)

    local = r.paid_at.astimezone(ZoneInfo(r.timezone))
    rows = [
        ("Date", local.strftime("%d %b %Y, %H:%M")),
        ("Member", f"{r.member_name} ({r.member_code})"),
        ("Payment method", r.method.replace("_", " ").title()),
    ]
    if r.reference:
        rows.append(("Reference", r.reference))
    y -= 9 * mm
    for label, value in rows:
        c.setFont("Helvetica", 8.5)
        c.drawString(x, y, label)
        c.setFont("Helvetica-Bold", 9)
        c.drawString(x + 35 * mm, y, value[:60])
        y -= 6 * mm

    y -= 3 * mm
    c.line(x, y, width - x, y)
    y -= 6 * mm
    c.setFont("Helvetica", 9)
    for description, amount in r.lines:
        c.drawString(x, y, description[:70])
        c.drawRightString(width - x, y, _money(amount, r.currency))
        y -= 6 * mm
    c.line(x, y + 2 * mm, width - x, y + 2 * mm)
    y -= 4 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(x, y, "Amount received")
    c.drawRightString(width - x, y, _money(r.amount_minor, r.currency))

    if r.voided:
        c.saveState()
        c.setFont("Helvetica-Bold", 48)
        c.setFillGray(0.75)
        c.translate(width / 2, height / 2)
        c.rotate(35)
        c.drawCentredString(0, 0, "VOID")
        c.restoreState()

    c.setFont("Helvetica", 7)
    c.drawString(
        x, 12 * mm, "Computer-generated receipt. No signature required. Issued via FitnessOS."
    )
    c.showPage()
    c.save()
    return buf.getvalue()
