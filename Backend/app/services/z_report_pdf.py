"""Rapport Z en PDF (ReportLab), rendu depuis l'enregistrement figé."""

from __future__ import annotations

from io import BytesIO
from typing import TYPE_CHECKING

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.utils.format import format_money

if TYPE_CHECKING:
    from app.models.cash import CashZReport


def _date(value) -> str:
    return value.strftime("%d/%m/%Y %H:%M") if value else "—"


def render_z_report_pdf(
    report: CashZReport,
    *,
    company_name: str | None,
    site_name: str | None,
    register_name: str | None,
    cashier_name: str | None,
    closed_by_name: str | None,
    symbol: str = "",
    decimals: int = 2,
) -> bytes:
    """Rend le rapport Z depuis ses totaux figés (aucun recalcul)."""
    buffer = BytesIO()
    page_width, page_height = A4
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setTitle(f"Rapport Z {report.number}")

    def money(value) -> str:
        return format_money(value, symbol=symbol, decimals=decimals)

    left = 40
    top = page_height - 50
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(left, top, f"Rapport Z {report.number}")
    pdf.setFont("Helvetica", 10)
    pdf.drawString(left, top - 18, f"Société : {company_name or report.company_id}")
    pdf.drawString(left, top - 32, f"Site : {site_name or report.site_id}")
    pdf.drawString(left, top - 46, f"Caisse : {register_name or report.cash_register_id}")
    pdf.drawRightString(page_width - left, top - 18, f"Ouverture : {_date(report.opened_at)}")
    pdf.drawRightString(page_width - left, top - 32, f"Fermeture : {_date(report.closed_at)}")
    pdf.drawRightString(page_width - left, top - 46, f"Caissier : {cashier_name or report.cashier_id}")

    y = top - 84
    pdf.line(left, y, page_width - left, y)
    y -= 20
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(left, y, "Ventilation par moyen de paiement")
    y -= 18
    pdf.setFont("Helvetica", 10)
    rows = [
        ("Espèces", report.payments_cash),
        ("Carte", report.payments_card),
        ("Mobile money", report.payments_mobile),
        ("Chèque", report.payments_cheque),
        ("Crédit", report.payments_credit),
    ]
    for label, value in rows:
        pdf.drawString(left + 10, y, label)
        pdf.drawRightString(page_width - left - 10, y, money(value))
        y -= 16

    y -= 8
    pdf.line(left, y, page_width - left, y)
    y -= 20
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(left, y, "Mouvements de caisse")
    y -= 18
    pdf.setFont("Helvetica", 10)
    for label, value in (
        ("Entrées (apports)", report.total_in),
        ("Sorties (dépenses, retraits)", report.total_out),
        ("Remboursements espèces", report.total_refund),
    ):
        pdf.drawString(left + 10, y, label)
        pdf.drawRightString(page_width - left - 10, y, money(value))
        y -= 16

    y -= 8
    pdf.line(left, y, page_width - left, y)
    y -= 22
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(left, y, "Comptage")
    y -= 18
    pdf.setFont("Helvetica", 10)
    for label, value in (
        ("Solde d'ouverture", report.opening_balance),
        ("Solde théorique", report.theoretical_cash),
        ("Montant compté", report.counted_cash),
        ("Écart", report.difference),
    ):
        pdf.drawString(left + 10, y, label)
        pdf.drawRightString(page_width - left - 10, y, money(value))
        y -= 16

    if report.comment:
        y -= 10
        pdf.setFont("Helvetica-Oblique", 9)
        pdf.drawString(left, y, f"Commentaire : {report.comment[:130]}")

    pdf.setFont("Helvetica", 8)
    pdf.drawString(left, 40, f"Fermé par : {closed_by_name or report.closed_by_id} — document figé, non modifiable")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
