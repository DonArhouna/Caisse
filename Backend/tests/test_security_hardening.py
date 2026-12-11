"""Durcissement des entrées/sorties : SVG, bombes d'image, injection CSV, imports bornés."""

from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image

from app.core.config import settings
from app.services.catalog_io import ImportError_, neutralize_cell, parse_import, rows_to_csv
from app.services.images import ImageValidationError, process_image


def png_bytes(size: tuple[int, int] = (800, 600)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, (10, 120, 200)).save(buffer, format="PNG")
    return buffer.getvalue()


SVG_PAYLOAD = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200">'
    b'<script>alert(document.cookie)</script><rect width="200" height="200"/></svg>'
)


# ── Images ────────────────────────────────────────────────────────────────


def test_svg_is_rejected_explicitly() -> None:
    with pytest.raises(ImageValidationError) as excinfo:
        process_image(SVG_PAYLOAD)
    assert "SVG" in str(excinfo.value)


def test_svg_renamed_as_png_is_rejected() -> None:
    # Le nom et le Content-Type du client ne comptent pas : seuls les octets.
    disguised = b"\x89PNG\r\n\x1a\n" + SVG_PAYLOAD
    with pytest.raises(ImageValidationError):
        process_image(disguised)


def test_huge_pixel_count_is_refused(monkeypatch) -> None:
    monkeypatch.setattr(settings, "image_max_pixels", 100)
    with pytest.raises(ImageValidationError) as excinfo:
        process_image(png_bytes((800, 600)))
    assert "pixels" in str(excinfo.value)


def test_regular_image_still_accepted_after_limit(monkeypatch) -> None:
    monkeypatch.setattr(settings, "image_max_pixels", 40_000_000)
    processed = process_image(png_bytes((300, 200)))
    assert processed.content_type == "image/jpeg"


# ── Export CSV : injection de formule ──────────────────────────────────────


@pytest.mark.parametrize("payload", ["=1+1", "+SUM(A1:A2)", "-2+3", "@SUM(A1)", "\tcmd", "\rcmd"])
def test_formula_prefixes_are_neutralized(payload: str) -> None:
    assert neutralize_cell(payload).startswith("'")


def test_ordinary_values_are_untouched() -> None:
    assert neutralize_cell("Riz parfumé") == "Riz parfumé"
    assert neutralize_cell("1500") == "1500"
    assert neutralize_cell(None) is None
    assert neutralize_cell(42) == 42


def test_csv_export_neutralizes_dangerous_cells() -> None:
    content = rows_to_csv(
        [
            {
                "code": '=HYPERLINK("http://evil")',
                "name": "@SUM(A1)",
                "category_code": "-1",
                "barcode": "2000000000017",
                "purchase_price": "10",
                "sale_price": "15",
                "tax_code": "",
                "unit_of_measure": "piece",
                "stock_min": "0",
                "is_active": "1",
            }
        ]
    ).decode("utf-8-sig")
    assert "'\"=HYPERLINK" not in content  # apostrophe + guillemet CSV (échappement)
    assert "'=HYPERLINK" in content
    assert "'@SUM(A1)" in content
    assert "'-1" in content
    assert "2000000000017" in content


# ── Import : bornes de taille et de lignes ─────────────────────────────────


def test_import_rejects_too_many_rows(monkeypatch) -> None:
    monkeypatch.setattr(settings, "import_max_rows", 2)
    content = "SKU;Désignation\nA;Un\nB;Deux\nC;Trois\n"
    with pytest.raises(ImportError_) as excinfo:
        parse_import(content.encode("utf-8"), "articles.csv")
    assert "Trop de lignes" in str(excinfo.value)


def test_import_accepts_rows_up_to_the_limit(monkeypatch) -> None:
    monkeypatch.setattr(settings, "import_max_rows", 3)
    content = "SKU;Désignation\nA;Un\nB;Deux\nC;Trois\n"
    assert len(parse_import(content.encode("utf-8"), "articles.csv")) == 3


def test_import_rejects_oversized_file(monkeypatch) -> None:
    monkeypatch.setattr(settings, "max_upload_size_mb", 1)
    content = b"SKU;Designation\n" + b"A;Un\n" * 400_000
    with pytest.raises(ImportError_) as excinfo:
        parse_import(content, "articles.csv")
    assert "trop volumineux" in str(excinfo.value)


def test_xlsx_import_is_bounded_too(monkeypatch) -> None:
    from openpyxl import Workbook

    monkeypatch.setattr(settings, "import_max_rows", 2)
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["SKU", "Désignation"])
    for index in range(5):
        sheet.append([f"A{index}", f"Article {index}"])
    buffer = BytesIO()
    workbook.save(buffer)

    with pytest.raises(ImportError_):
        parse_import(buffer.getvalue(), "articles.xlsx")
