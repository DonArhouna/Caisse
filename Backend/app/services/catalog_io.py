"""Import / export du catalogue (CSV et Excel) avec rapport d'erreurs ligne par ligne.

Règles :

- l'export CSV inclut un BOM UTF-8 (Excel Windows) et un séparateur `;` ;
- l'import est **transactionnel** : si une seule ligne est invalide, aucune
  écriture n'est effectuée et le rapport liste chaque erreur (`line`, `field`,
  `message`) — le mode `partial=True` accepte les lignes valides.
- l'import met à jour l'article si le SKU existe déjà dans la société.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.category import Category
from app.models.organization import Company, Currency
from app.models.product import Product
from app.models.taxes import TaxCode
from app.services import barcodes
from app.services.products import ProductError, _check_barcode_available, _check_code_available
from app.utils.format import quantize_amount

EXPORT_COLUMNS: list[tuple[str, str]] = [
    ("code", "SKU"),
    ("name", "Désignation"),
    ("category_code", "Catégorie"),
    ("barcode", "Code-barres"),
    ("purchase_price", "Prix d'achat"),
    ("sale_price", "Prix de vente"),
    ("tax_code", "Code taxe"),
    ("unit_of_measure", "Unité"),
    ("stock_min", "Stock min"),
    ("is_active", "Actif"),
]

REQUIRED_COLUMNS = {"code", "name"}

CSV_DELIMITER = ";"


class ImportError_(ValueError):
    """Fichier d'import illisible (en-tête manquant, format inconnu)."""


@dataclass
class ImportIssue:
    line: int
    field: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {"line": self.line, "field": self.field, "message": self.message}


@dataclass
class ImportReport:
    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: list[ImportIssue] = field(default_factory=list)
    preview: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, Any]:
        return {
            "created": self.created,
            "updated": self.updated,
            "skipped": self.skipped,
            "errors": [issue.as_dict() for issue in self.errors],
            "preview": self.preview,
            "ok": self.ok,
        }


def _row_to_dict(
    product: Product, category_code: str | None, tax_code: str | None, *, include_costs: bool = True
) -> dict[str, Any]:
    return {
        "code": product.code,
        "name": product.name,
        "category_code": category_code or "",
        "barcode": product.barcode or "",
        "purchase_price": (str(product.purchase_price) if include_costs and product.purchase_price is not None else ""),
        "sale_price": str(product.sale_price) if product.sale_price is not None else "",
        "tax_code": tax_code or "",
        "unit_of_measure": product.unit_of_measure,
        "stock_min": str(product.stock_min) if product.stock_min is not None else "",
        "is_active": "1" if product.is_active else "0",
    }


async def _related_codes(session: AsyncSession, products: list[Product]) -> tuple[dict[int, str], dict[Any, str]]:
    category_ids = {p.category_id for p in products if p.category_id}
    tax_ids = {p.tax_code_id for p in products if p.tax_code_id}
    categories: dict[int, str] = {}
    taxes: dict[Any, str] = {}
    if category_ids:
        rows = (await session.execute(select(Category.id, Category.code).where(Category.id.in_(category_ids)))).all()
        categories = {row[0]: row[1] for row in rows}
    if tax_ids:
        rows = (await session.execute(select(TaxCode.id, TaxCode.code).where(TaxCode.id.in_(tax_ids)))).all()
        taxes = {row[0]: row[1] for row in rows}
    return categories, taxes


async def products_to_rows(
    session: AsyncSession, products: list[Product], *, include_costs: bool = True
) -> list[dict[str, Any]]:
    categories, taxes = await _related_codes(session, products)
    return [
        _row_to_dict(p, categories.get(p.category_id or 0), taxes.get(p.tax_code_id), include_costs=include_costs)
        for p in products
    ]


# Préfixes qui déclenchent une formule dans Excel / LibreOffice / Sheets.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def neutralize_cell(value: Any) -> Any:
    """Neutralise les débuts de cellule interprétables comme formule (CSV injection).

    Une valeur `=cmd|'/c calc'!A1` exporterait sinon une formule active chez le
    destinataire. On préfixe d'une apostrophe : Excel affiche le texte brut.
    """
    if not isinstance(value, str):
        return value
    if value[:1] in _FORMULA_PREFIXES or value.lstrip(" ").startswith(("=", "+", "-", "@")):
        return f"'{value}"
    return value


def rows_to_csv(rows: list[dict[str, Any]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=[key for key, _ in EXPORT_COLUMNS], delimiter=CSV_DELIMITER)
    writer.writeheader()
    writer.writerows({key: neutralize_cell(value) for key, value in row.items()} for row in rows)
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def rows_to_xlsx(rows: list[dict[str, Any]]) -> bytes:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Articles"
    sheet.append([label for _, label in EXPORT_COLUMNS])
    for row in rows:
        sheet.append([neutralize_cell(row.get(key, "")) for key, _ in EXPORT_COLUMNS])
    for column_index, (_, label) in enumerate(EXPORT_COLUMNS, start=1):
        sheet.column_dimensions[sheet.cell(row=1, column=column_index).column_letter].width = max(12, len(label) + 4)
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _normalize_header(header: str) -> str:
    key = header.strip().lower()
    aliases = {
        "sku": "code",
        "code": "code",
        "désignation": "name",
        "designation": "name",
        "nom": "name",
        "name": "name",
        "catégorie": "category_code",
        "categorie": "category_code",
        "category": "category_code",
        "category_code": "category_code",
        "code-barres": "barcode",
        "code barres": "barcode",
        "barcode": "barcode",
        "prix d'achat": "purchase_price",
        "purchase_price": "purchase_price",
        "prix de vente": "sale_price",
        "sale_price": "sale_price",
        "code taxe": "tax_code",
        "tax_code": "tax_code",
        "unité": "unit_of_measure",
        "unite": "unit_of_measure",
        "unit_of_measure": "unit_of_measure",
        "stock min": "stock_min",
        "stock_min": "stock_min",
        "actif": "is_active",
        "is_active": "is_active",
    }
    return aliases.get(key, key)


def parse_import(content: bytes, filename: str) -> list[dict[str, Any]]:
    """Lit le fichier et retourne les lignes brutes (avec `_line` = numéro Excel/CSV)."""
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise ImportError_(f"Fichier trop volumineux (max {settings.max_upload_size_mb} Mo)")
    name = filename.lower()
    rows: list[dict[str, Any]] = []
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = workbook.active
        iterator = sheet.iter_rows(values_only=True)
        try:
            header = [_normalize_header(str(cell or "")) for cell in next(iterator)]
        except StopIteration as exc:
            raise ImportError_("Fichier Excel vide") from exc
        for line, values in enumerate(iterator, start=2):
            if values is None or all(value in (None, "") for value in values):
                continue
            rows.append({"_line": line, **{header[i]: values[i] for i in range(min(len(header), len(values)))}})
            if len(rows) > settings.import_max_rows:
                workbook.close()
                raise ImportError_(f"Trop de lignes : maximum {settings.import_max_rows} lignes par import")
        workbook.close()
    elif name.endswith((".csv", ".txt")):
        text = content.decode("utf-8-sig", errors="replace")
        sample = text[:2000]
        delimiter = CSV_DELIMITER if sample.count(";") >= sample.count(",") else ","
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        if reader.fieldnames is None:
            raise ImportError_("Fichier CSV vide")
        mapping = {field: _normalize_header(field) for field in reader.fieldnames}
        for line, row in enumerate(reader, start=2):
            rows.append({"_line": line, **{mapping[key]: value for key, value in row.items() if key in mapping}})
            if len(rows) > settings.import_max_rows:
                raise ImportError_(f"Trop de lignes : maximum {settings.import_max_rows} lignes par import")
    else:
        raise ImportError_("Format non supporté : utilisez un fichier .csv ou .xlsx")

    if rows and not REQUIRED_COLUMNS.issubset({key for key in rows[0] if not key.startswith("_")}):
        raise ImportError_("Colonnes obligatoires manquantes : SKU et Désignation")
    return rows


def _truthy(value: Any) -> bool:
    return str(value).strip().lower() not in ("", "0", "false", "non", "no", "inactif")


async def import_products(
    session: AsyncSession,
    ctx,
    content: bytes,
    filename: str,
    *,
    partial: bool = False,
) -> ImportReport:
    rows = parse_import(content, filename)
    report = ImportReport(preview=rows[:5])
    company_id = ctx.company_id

    categories = {
        code: cid
        for cid, code in (
            await session.execute(
                select(Category.id, Category.code).where(
                    Category.company_id == company_id, Category.deleted_at.is_(None)
                )
            )
        ).all()
    }
    taxes = {
        code: tid
        for tid, code in (
            await session.execute(
                select(TaxCode.id, TaxCode.code).where(TaxCode.company_id == company_id, TaxCode.deleted_at.is_(None))
            )
        ).all()
    }

    prepared: list[dict[str, Any]] = []
    for row in rows:
        line = int(row.get("_line", 0) or 0)
        code = str(row.get("code") or "").strip().upper()
        name = str(row.get("name") or "").strip()
        if not code:
            report.errors.append(ImportIssue(line, "code", "SKU obligatoire"))
            continue
        if not name:
            report.errors.append(ImportIssue(line, "name", "Désignation obligatoire"))
            continue
        barcode = str(row.get("barcode") or "").strip() or None
        if barcode:
            try:
                barcode = barcodes.validate_barcode(barcode)
            except barcodes.BarcodeError as exc:
                report.errors.append(ImportIssue(line, "barcode", str(exc)))
                continue
        try:
            purchase_price = quantize_amount(row.get("purchase_price") or None, 2)
            sale_price = quantize_amount(row.get("sale_price") or None, 2)
            stock_min = quantize_amount(row.get("stock_min") or None, 3)
        except ValueError as exc:
            report.errors.append(ImportIssue(line, "price", str(exc)))
            continue
        category_code = str(row.get("category_code") or "").strip().upper()
        if category_code and category_code not in categories:
            report.errors.append(ImportIssue(line, "category_code", f"Catégorie inconnue : {category_code}"))
            continue
        tax_code = str(row.get("tax_code") or "").strip().upper()
        if tax_code and tax_code not in taxes:
            report.errors.append(ImportIssue(line, "tax_code", f"Code de taxe inconnu : {tax_code}"))
            continue
        prepared.append(
            {
                "line": line,
                "code": code,
                "name": name,
                "barcode": barcode,
                "purchase_price": purchase_price,
                "sale_price": sale_price,
                "stock_min": stock_min,
                "category_id": categories.get(category_code) if category_code else None,
                "tax_code_id": taxes.get(tax_code) if tax_code else None,
                "unit_of_measure": str(row.get("unit_of_measure") or "piece").strip() or "piece",
                "is_active": _truthy(row.get("is_active", 1)),
            }
        )

    if report.errors and not partial:
        return report

    existing = {
        product.code: product
        for product in (
            await session.execute(select(Product).where(Product.company_id == company_id, Product.deleted_at.is_(None)))
        )
        .scalars()
        .all()
    }

    for item in prepared:
        product = existing.get(item["code"])
        try:
            if product is None:
                await _check_code_available(session, company_id, item["code"])
                if item["barcode"]:
                    await _check_barcode_available(session, company_id, item["barcode"])
                product = Product(
                    code=item["code"],
                    company_id=company_id,
                    name=item["name"],
                    barcode=item["barcode"],
                    barcode_type="ean13" if item["barcode"] and barcodes.is_valid_ean13(item["barcode"]) else "code128",
                    purchase_price=item["purchase_price"],
                    sale_price=item["sale_price"],
                    stock_min=item["stock_min"],
                    category_id=item["category_id"],
                    tax_code_id=item["tax_code_id"],
                    unit_of_measure=item["unit_of_measure"],
                    is_active=item["is_active"],
                    qr_payload=item["barcode"],
                )
                session.add(product)
                await session.flush()
                report.created += 1
            else:
                if item["barcode"] and item["barcode"] != product.barcode:
                    await _check_barcode_available(session, company_id, item["barcode"], exclude_id=product.id)
                    product.barcode = item["barcode"]
                product.name = item["name"]
                product.purchase_price = item["purchase_price"]
                product.sale_price = item["sale_price"]
                product.stock_min = item["stock_min"]
                product.category_id = item["category_id"]
                product.tax_code_id = item["tax_code_id"]
                product.unit_of_measure = item["unit_of_measure"]
                product.is_active = item["is_active"]
                report.updated += 1
            await session.flush()
        except (ProductError, ValueError) as exc:
            await session.flush()
            report.errors.append(ImportIssue(item["line"], "code", str(exc)))
            if not partial:
                return report
    return report


async def company_currency(session: AsyncSession, company_id: int | None) -> tuple[str, int]:
    if company_id is None:
        return "", 2
    row = (
        await session.execute(
            select(Currency.symbol, Currency.decimals)
            .join(Company, Company.currency_code == Currency.code)
            .where(Company.id == company_id)
        )
    ).first()
    return (row[0], int(row[1])) if row else ("", 2)
