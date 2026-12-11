"""Bon de commande fournisseur en PDF (ReportLab, une page suffit en général)."""

from __future__ import annotations

from io import BytesIO
from typing import TYPE_CHECKING

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

if TYPE_CHECKING:
    from decimal import Decimal

STATUS_LABELS = {
    "draft": "Brouillon",
    "sent": "Envoyé",
    "partially_received": "Partiellement reçu",
    "received": "Reçu",
    "cancelled": "Annulé",
}


def _money(value: Decimal | None) -> str:
    if value is None:
        return "—"
    return f"{value:,.2f}".replace(",", " ").replace(".", ",")


def _date(value) -> str:
    return value.strftime("%d/%m/%Y") if value else "—"


def render_purchase_order_pdf(order, supplier_name: str | None, company_name: str | None) -> bytes:
    """Rend le bon de commande : en-tête, lignes, totaux, pied de page."""
    buffer = BytesIO()
    page_width, page_height = A4
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setTitle(f"Bon de commande {order.code}")

    left = 40
    top = page_height - 50
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(left, top, f"Bon de commande {order.code}")
    pdf.setFont("Helvetica", 10)
    pdf.drawString(left, top - 16, f"Société : {company_name or '—'}")
    pdf.drawString(left, top - 30, f"Fournisseur : {supplier_name or order.supplier_id}")
    pdf.drawString(left, top - 44, f"Statut : {STATUS_LABELS.get(order.status, order.status)}")
    pdf.drawString(left, top - 58, f"Commandé le : {_date(order.ordered_at)}")
    pdf.drawString(left + 300, top - 44, f"Référence : {order.reference or '—'}")
    pdf.drawString(left + 300, top - 58, f"Livraison prévue : {_date(order.expected_at)}")

    y = top - 90
    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(left, y, "Article")
    pdf.drawString(left + 240, y, "Qté")
    pdf.drawString(left + 300, y, "Prix unit.")
    pdf.drawString(left + 390, y, "TVA")
    pdf.drawString(left + 440, y, "Total HT")
    pdf.line(left, y - 4, page_width - left, y - 4)
    y -= 18

    pdf.setFont("Helvetica", 9)
    for line in order.lines:
        if y < 120:
            pdf.showPage()
            y = page_height - 60
            pdf.setFont("Helvetica", 9)
        label = f"{line.product_code} — {line.description}" if line.description else line.product_code
        pdf.drawString(left, y, label[:55])
        pdf.drawString(left + 240, y, str(line.quantity))
        pdf.drawString(left + 300, y, _money(line.unit_price))
        pdf.drawString(left + 390, y, f"{line.tax_rate} %")
        pdf.drawString(left + 440, y, _money(line.line_total))
        y -= 16

    y -= 10
    pdf.line(left + 300, y, page_width - left, y)
    y -= 18
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(left + 300, y, "Sous-total HT")
    pdf.drawRightString(page_width - left, y, _money(order.subtotal))
    pdf.drawString(left + 300, y - 16, "TVA")
    pdf.drawRightString(page_width - left, y - 16, _money(order.total_tax))
    pdf.drawString(left + 300, y - 32, "Total TTC")
    pdf.drawRightString(page_width - left, y - 32, _money(order.total_amount))

    if order.notes:
        pdf.setFont("Helvetica", 9)
        pdf.drawString(left, y - 60, f"Notes : {order.notes[:120]}")

    pdf.setFont("Helvetica", 8)
    pdf.drawString(left, 40, f"Document généré depuis Caisse POS — {_date(order.ordered_at)}")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
