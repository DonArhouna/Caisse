"""Import / export du catalogue : CSV, Excel, rapport d'erreurs ligne par ligne."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.product import Product
from app.services.catalog_io import (
    ImportError_,
    import_products,
    parse_import,
    products_to_rows,
    rows_to_csv,
    rows_to_xlsx,
)
from tests.factories import make_company, make_role, make_user


async def _ctx(db_session, api_client=None, company_code: str = "IO", permissions=None):
    """Contexte minimal (utilisateur + société) pour les services d'import."""
    from app.api.deps import build_context

    company = await make_company(db_session, company_code)
    role = await make_role(
        db_session,
        f"io_admin_{company_code.lower()}",
        permissions or ["products:create", "products:view", "products:export"],
        company.id,
    )
    user = await make_user(db_session, f"io-{company_code.lower()}@exemple.com", role=role, company=company)
    ctx = await build_context(db_session, user, company.id, None)
    return company, ctx


CSV_OK = "SKU;Désignation;Catégorie;Code-barres;Prix d'achat;Prix de vente;Code taxe;Unité;Stock min;Actif\n"
CSV_OK += "ART-IO-1;Riz parfumé;;4006381333931;1000;1500;;sac;5;1\n"


def test_parse_import_reads_semicolon_csv() -> None:
    rows = parse_import(CSV_OK.encode("utf-8"), "articles.csv")
    assert rows[0]["_line"] == 2
    assert rows[0]["code"] == "ART-IO-1"
    assert rows[0]["sale_price"] == "1500"


def test_parse_import_rejects_unknown_format() -> None:
    with pytest.raises(ImportError_):
        parse_import(b"whatever", "articles.pdf")


def test_parse_import_requires_mandatory_columns() -> None:
    with pytest.raises(ImportError_):
        parse_import(b"Prix;Nom\n1;Test\n", "articles.csv")


@pytest.mark.asyncio
async def test_import_creates_product_and_exports(db_session):
    company, ctx = await _ctx(db_session, company_code="IO-OK")

    report = await import_products(db_session, ctx, CSV_OK.encode("utf-8"), "articles.csv")
    assert report.ok, report.as_dict()
    assert report.created == 1

    product = (await db_session.execute(select(Product).where(Product.company_id == company.id))).scalar_one()
    assert product.code == "ART-IO-1"
    assert str(product.sale_price) == "1500.00"

    rows = await products_to_rows(db_session, [product])
    csv_content = rows_to_csv(rows)
    assert csv_content.startswith(b"\xef\xbb\xbf")  # BOM UTF-8 pour Excel
    assert b"ART-IO-1" in csv_content

    xlsx = rows_to_xlsx(rows)
    assert xlsx.startswith(b"PK")  # archive zip d'un .xlsx


@pytest.mark.asyncio
async def test_import_reports_errors_line_by_line_without_writing(db_session):
    company, ctx = await _ctx(db_session, company_code="IO-ERR")
    content = CSV_OK + "ART-IO-2;;;4006381333931;10;10;;;0;1\nART-IO-3;Nom valide;;code invalide;10;10;;;0;1\n"

    report = await import_products(db_session, ctx, content.encode("utf-8"), "articles.csv")
    assert not report.ok
    fields = {(issue.line, issue.field) for issue in report.errors}
    assert (3, "name") in fields
    assert (4, "barcode") in fields

    rows = (await db_session.execute(select(Product).where(Product.company_id == company.id))).scalars().all()
    assert rows == []  # transactionnel : aucune écriture


@pytest.mark.asyncio
async def test_import_updates_existing_product(db_session):
    company, ctx = await _ctx(db_session, company_code="IO-UPD")
    await import_products(db_session, ctx, CSV_OK.encode("utf-8"), "articles.csv")

    updated = CSV_OK.replace("Riz parfumé", "Riz parfumé premium").replace("1500", "1750")
    report = await import_products(db_session, ctx, updated.encode("utf-8"), "articles.csv")
    assert report.ok and report.updated == 1

    product = (await db_session.execute(select(Product).where(Product.company_id == company.id))).scalar_one()
    await db_session.refresh(product)
    assert product.name == "Riz parfumé premium"
    assert str(product.sale_price) == "1750.00"


@pytest.mark.asyncio
async def test_xlsx_import_roundtrip(db_session):
    company, ctx = await _ctx(db_session, company_code="IO-XLSX")
    await import_products(db_session, ctx, CSV_OK.encode("utf-8"), "articles.csv")
    product = (await db_session.execute(select(Product).where(Product.company_id == company.id))).scalar_one()
    rows = await products_to_rows(db_session, [product])

    xlsx = rows_to_xlsx(rows)
    report = await import_products(db_session, ctx, xlsx, "articles.xlsx")
    assert report.ok, report.as_dict()
    assert report.updated == 1
