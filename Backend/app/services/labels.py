"""Étiquettes PDF (ReportLab) : planche configurable, nom + prix + code-barres.

La planche décrit `colonnes x lignes`, marges et gouttières ; la taille de
l'étiquette se déduit de la page. Le format par défaut d'une société est stocké
dans `companies.label_sheet_format`.
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO

from reportlab.lib.pagesizes import A4, A5
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.utils.barcode import generate_barcode_png

PAGE_SIZES = {"A4": A4, "A5": A5}


class LabelError(ValueError):
    """Paramètres d'étiquette invalides."""


@dataclass(frozen=True)
class SheetFormat:
    code: str
    page: str
    columns: int
    rows: int
    margin_mm: float
    gutter_mm: float
    description: str


SHEET_FORMATS: dict[str, SheetFormat] = {
    "a4_3x8": SheetFormat("a4_3x8", "A4", 3, 8, 8.0, 2.0, "A4 - 3 x 8 (24 étiquettes)"),
    "a4_3x7": SheetFormat("a4_3x7", "A4", 3, 7, 10.0, 3.0, "A4 - 3 x 7 (21 étiquettes)"),
    "a4_2x5": SheetFormat("a4_2x5", "A4", 2, 5, 12.0, 4.0, "A4 - 2 x 5 (10 grandes étiquettes)"),
    "a5_2x6": SheetFormat("a5_2x6", "A5", 2, 6, 6.0, 2.0, "A5 - 2 x 6 (12 étiquettes)"),
}

DEFAULT_SHEET_FORMAT = "a4_3x8"


def get_sheet_format(code: str | None) -> SheetFormat:
    key = (code or DEFAULT_SHEET_FORMAT).lower()
    if key not in SHEET_FORMATS:
        raise LabelError(f"Planche inconnue : {code} (valeurs acceptées : {', '.join(SHEET_FORMATS)})")
    return SHEET_FORMATS[key]


@dataclass(frozen=True)
class LabelData:
    """Contenu d'une étiquette (déjà formaté côté routeur)."""

    name: str
    price_text: str
    barcode: str
    sku: str = ""
    barcode_type: str = "ean13"


def _split_lines(text: str, max_chars: int, max_lines: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
        if len(lines) == max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    return lines[:max_lines]


def render_labels_pdf(
    labels: list[LabelData],
    *,
    sheet: str | None = DEFAULT_SHEET_FORMAT,
    title: str = "Étiquettes articles",
) -> bytes:
    """Produit un PDF contenant chaque `LabelData` répété selon la quantité demandée."""
    if not labels:
        raise LabelError("Aucune étiquette à générer")
    fmt = get_sheet_format(sheet)
    page_size = PAGE_SIZES[fmt.page]
    per_page = fmt.columns * fmt.rows
    margin = fmt.margin_mm * mm
    gutter = fmt.gutter_mm * mm
    usable_width = page_size[0] - 2 * margin - (fmt.columns - 1) * gutter
    usable_height = page_size[1] - 2 * margin - (fmt.rows - 1) * gutter
    label_width = usable_width / fmt.columns
    label_height = usable_height / fmt.rows

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=page_size)
    pdf.setTitle(title)

    for index, label in enumerate(labels):
        slot = index % per_page
        if slot == 0 and index > 0:
            pdf.showPage()
        column = slot % fmt.columns
        row = slot // fmt.columns
        x = margin + column * (label_width + gutter)
        y = page_size[1] - margin - (row + 1) * label_height - row * gutter
        _draw_label(pdf, label, x, y, label_width, label_height)

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _draw_label(
    pdf: canvas.Canvas,
    label: LabelData,
    x: float,
    y: float,
    width: float,
    height: float,
) -> None:
    padding = 1.5 * mm
    pdf.setStrokeColorRGB(0.82, 0.82, 0.82)
    pdf.setLineWidth(0.4)
    pdf.rect(x, y, width, height, stroke=1, fill=0)

    inner_width = width - 2 * padding
    name_lines = _split_lines(label.name.upper(), max_chars=max(8, int(inner_width / (1.6 * mm))), max_lines=2)
    text_y = y + height - padding - 3.2 * mm
    pdf.setFillColorRGB(0.1, 0.1, 0.1)
    pdf.setFont("Helvetica-Bold", 7.5)
    for line in name_lines:
        pdf.drawString(x + padding, text_y, line[:40])
        text_y -= 3.4 * mm

    pdf.setFont("Helvetica-Bold", 9.5)
    pdf.drawRightString(x + width - padding, text_y + 0.6 * mm, label.price_text[:22])

    barcode_height = max(8 * mm, height - (text_y - y) - 4 * mm)
    barcode_width = min(inner_width, width * 0.82)
    try:
        image = ImageReader(BytesIO(generate_barcode_png(label.barcode, label.barcode_type)))
        pdf.drawImage(
            image,
            x + (width - barcode_width) / 2,
            y + padding,
            width=barcode_width,
            height=max(6 * mm, barcode_height),
            preserveAspectRatio=True,
            anchor="sw",
        )
    except Exception:  # code non encodable : on garde le texte seul
        pdf.setFont("Courier", 7)
        pdf.drawString(x + padding, y + padding, label.barcode[:24])
