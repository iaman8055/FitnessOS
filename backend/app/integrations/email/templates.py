# ruff: noqa: E501  (HTML email markup)
"""Branded HTML emails. Table layout and inline styles so they render in Gmail, Outlook and
phone mail apps. Every HTML email is sent with a plain-text twin."""

from dataclasses import dataclass
from html import escape

LIME = "#c6f432"
INK = "#101312"
MUTED = "#5f6663"
PAGE = "#f4f5f2"
BORDER = "#e3e5e0"


@dataclass(frozen=True, slots=True)
class Row:
    label: str
    value: str


def button(label: str, url: str) -> str:
    return (
        f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:24px 0">'
        f'<tr><td style="border-radius:10px;background:{INK}">'
        f'<a href="{escape(url)}" style="display:inline-block;padding:14px 28px;font-weight:700;'
        f'font-size:15px;color:#ffffff;text-decoration:none;border-radius:10px">'
        f"{escape(label)}</a></td></tr></table>"
    )


def details(rows: list[Row]) -> str:
    cells = "".join(
        f'<tr><td style="padding:8px 0;color:{MUTED};font-size:14px;width:40%">{escape(r.label)}</td>'
        f'<td style="padding:8px 0;font-size:14px;font-weight:600;color:{INK}">{escape(r.value)}</td></tr>'
        for r in rows
    )
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="border-top:1px solid {BORDER};border-bottom:1px solid {BORDER};margin:16px 0">'
        f"{cells}</table>"
    )


def paragraph(text: str) -> str:
    return (
        f'<p style="margin:0 0 14px;font-size:15px;line-height:1.6;color:{INK}">{escape(text)}</p>'
    )


def layout(
    *,
    title: str,
    body: str,
    preheader: str = "",
    brand: str = "FitnessOS",
    footer: str = "",
) -> str:
    """A full HTML email: brand header, a white card with ``body`` (already-safe HTML), footer."""
    foot = (
        escape(footer)
        if footer
        else ("You're receiving this because someone set up an account for you on FitnessOS.")
    )
    initial = escape((brand.strip() or "F")[0].upper())
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>{escape(title)}</title></head>
<body style="margin:0;padding:0;background:{PAGE};font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif">
<span style="display:none;max-height:0;overflow:hidden;opacity:0">{escape(preheader)}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAGE}">
<tr><td align="center" style="padding:32px 16px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px">
    <tr><td style="padding:0 4px 18px">
      <table role="presentation" cellpadding="0" cellspacing="0"><tr>
        <td style="width:36px;height:36px;border-radius:9px;background:{LIME};text-align:center;
            font-weight:800;font-size:17px;color:{INK}">{initial}</td>
        <td style="padding-left:10px;font-weight:800;font-size:17px;color:{INK}">{escape(brand)}</td>
      </tr></table>
    </td></tr>
    <tr><td style="background:#ffffff;border:1px solid {BORDER};border-radius:16px;padding:32px 28px">
      <h1 style="margin:0 0 18px;font-size:22px;line-height:1.3;color:{INK}">{escape(title)}</h1>
      {body}
    </td></tr>
    <tr><td style="padding:18px 8px 0;font-size:12px;line-height:1.6;color:{MUTED};text-align:center">
      {foot}<br>Powered by FitnessOS
    </td></tr>
  </table>
</td></tr></table>
</body></html>"""
