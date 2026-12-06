"""CSV and PDF rendering of a report result (Phase 16, ADR-040). Values are formatted the same
way in both: money in major units, dates ISO in CSV and human-readable in PDF, times in the
report's timezone."""

import csv
import io
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.modules.reports.registry import PDF_MAX_ROWS, Column, ReportDef, ReportResult, SummaryItem

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _safe(text: str) -> str:
    """Stop spreadsheet apps from running a cell as a formula (CSV injection)."""
    return "'" + text if text.startswith(_FORMULA_START) else text


def _major(minor: int) -> str:
    sign = "-" if minor < 0 else ""
    whole, frac = divmod(abs(int(minor)), 100)
    return f"{sign}{whole}.{frac:02d}"


def _money_human(minor: int, currency: str | None) -> str:
    sign = "-" if minor < 0 else ""
    whole, frac = divmod(abs(int(minor)), 100)
    # Built-in PDF fonts lack the rupee glyph, so use the ISO code.
    return f"{sign}{currency + ' ' if currency else ''}{whole:,}.{frac:02d}"


def cell(
    col: Column, row: dict[str, Any], result: ReportResult, tz: ZoneInfo, *, human: bool
) -> str:
    v = row.get(col.key)
    if v is None or v == "":
        return ""
    if col.kind == "money":
        cur = row.get(col.currency_key) if col.currency_key else result.currency
        return _money_human(int(v), cur) if human else _major(int(v))
    if col.kind == "datetime" and isinstance(v, datetime):
        local = v.astimezone(tz)
        return local.strftime("%d %b %Y %H:%M") if human else local.strftime("%Y-%m-%d %H:%M")
    if col.kind == "date" and isinstance(v, date):
        return v.strftime("%d %b %Y") if human else v.isoformat()
    if col.kind == "percent":
        return f"{float(v):.1f}%" if human else f"{float(v):.1f}"
    if col.kind == "status" and human:
        return str(v).replace("_", " ").capitalize()
    if col.kind == "number" and human and isinstance(v, int):
        return f"{v:,}"
    return str(v)


def summary_text(item: SummaryItem, result: ReportResult) -> str:
    if item.value is None:
        return "-"
    if item.kind == "money":
        return _money_human(int(item.value), item.currency or result.currency)
    if item.kind == "percent":
        return f"{float(item.value):.1f}%"
    if isinstance(item.value, int):
        return f"{item.value:,}"
    return str(item.value)


def _header(col: Column, result: ReportResult) -> str:
    if col.kind == "money" and not col.currency_key and result.currency:
        return f"{col.label} ({result.currency})"
    if col.kind == "percent":
        return f"{col.label} (%)"
    return col.label


def render_csv(report: ReportDef, result: ReportResult, tz: ZoneInfo) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    cols = list(report.columns)
    extra_currency = any(c.currency_key for c in cols) and not any(
        c.key == "currency" for c in cols
    )
    w.writerow([_header(c, result) for c in cols] + (["Currency"] if extra_currency else []))
    for row in result.rows:
        values = [_safe(cell(c, row, result, tz, human=False)) for c in cols]
        if extra_currency:
            values.append(str(row.get("currency") or ""))
        w.writerow(values)
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM so Excel reads UTF-8


def render_pdf(
    report: ReportDef,
    result: ReportResult,
    tz: ZoneInfo,
    *,
    org_name: str,
    filters_text: str,
    generated_at: datetime,
) -> bytes:
    buf = io.BytesIO()
    page = landscape(A4)
    doc = SimpleDocTemplate(
        buf,
        pagesize=page,
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=10 * mm,
        bottomMargin=12 * mm,
        title=f"{report.title} - {org_name}",
    )
    styles = getSampleStyleSheet()
    small = styles["BodyText"].clone("small", fontSize=7, leading=8.5)
    story: list[Any] = [
        Paragraph(f"{_esc(org_name)} · {_esc(report.title)}", styles["Title"]),
        Paragraph(_esc(filters_text), styles["BodyText"]),
        Paragraph(
            f"Generated {generated_at.astimezone(tz):%d %b %Y %H:%M} ({tz.key})",
            styles["BodyText"],
        ),
        Spacer(1, 4 * mm),
    ]
    if result.summary:
        pairs = [(s.label, summary_text(s, result)) for s in result.summary]
        grid = [
            [Paragraph(f"<b>{_esc(v)}</b><br/>{_esc(k)}", small) for k, v in pairs[i : i + 6]]
            for i in range(0, len(pairs), 6)
        ]
        t = Table(grid, hAlign="LEFT", colWidths=[45 * mm] * min(6, len(pairs)))
        t.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.4, colors.lightgrey),
                    ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.lightgrey),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story += [t, Spacer(1, 4 * mm)]
    rows = result.rows[:PDF_MAX_ROWS]
    cols = list(report.columns)
    data = [[Paragraph(f"<b>{_esc(_header(c, result))}</b>", small) for c in cols]]
    for row in rows:
        data.append(
            [Paragraph(_esc(cell(c, row, result, tz, human=True)[:120]), small) for c in cols]
        )
    if len(data) == 1:
        story.append(Paragraph("No rows match these filters.", styles["BodyText"]))
    else:
        width = page[0] - 20 * mm
        table = Table(data, repeatRows=1, colWidths=[width / len(cols)] * len(cols))
        style: list[Any] = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EDEFF2")),
            ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.grey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8F9FA")]),
        ]
        for i, c in enumerate(cols):
            if c.kind in ("money", "number", "percent"):
                style.append(("ALIGN", (i, 0), (i, -1), "RIGHT"))
        table.setStyle(TableStyle(style))
        story.append(table)
    notes = list(result.notes)
    if len(result.rows) > PDF_MAX_ROWS:
        notes.append(f"The PDF shows the first {PDF_MAX_ROWS:,} rows; export CSV for all of them.")
    for n in notes:
        story += [Spacer(1, 2 * mm), Paragraph(_esc(n), small)]

    def footer(canvas: Any, d: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.drawRightString(page[0] - 10 * mm, 6 * mm, f"Page {d.page}")
        canvas.drawString(10 * mm, 6 * mm, f"{org_name} · {report.title}"[:120])
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
