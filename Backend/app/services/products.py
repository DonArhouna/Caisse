"""Articles : CRUD multi-société, filtres de liste, scan code-barres, images, variantes."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.category import Category
from app.models.organization import Company, Currency
from app.models.product import Product, ProductVariant
from app.models.stock import StockLevel
from app.models.supplier import Supplier
from app.models.taxes import TaxCode
from app.repositories.base import BaseRepository
from app.services import barcodes
from app.services.images import ProcessedImage, build_image_keys, process_image
from app.services.storage import StorageBackend, get_storage
from app.utils.format import quantize_amount

SORTABLE = {
    "code": Product.code,
    "name": Product.name,
    "sale_price": Product.sale_price,
    "purchase_price": Product.purchase_price,
    "created_at": Product.created_at,
    "updated_at": Product.updated_at,
    "stock_min": Product.stock_min,
}


class ProductError(ValueError):
    """Opération refusée (doublon, référence inconnue, code-barres invalide)."""


class ProductRepository(BaseRepository[Product]):
    model = Product
    default_order = Product.name

    def base_query(self, *, include_site: bool | None = None):  # type: ignore[override]
        # Les articles ne sont pas rattachés à un site (stock par dépôt) et les
        # variantes sont chargées explicitement pour éviter tout lazy-load async.
        return super().base_query(include_site=False)


async def variants_for(session: AsyncSession, product_ids: list[int]) -> dict[int, list[ProductVariant]]:
    """Variantes actives, groupées par article (une seule requête)."""
    if not product_ids:
        return {}
    rows = (
        (
            await session.execute(
                select(ProductVariant).where(
                    ProductVariant.product_id.in_(product_ids), ProductVariant.deleted_at.is_(None)
                )
            )
        )
        .scalars()
        .all()
    )
    result: dict[int, list[ProductVariant]] = {}
    for row in rows:
        result.setdefault(row.product_id, []).append(row)
    return result


# ── Helpers ────────────────────────────────────────────────────────────────


async def currency_info(session: AsyncSession, company_id: int | None) -> tuple[str, int]:
    """(symbole, décimales) de la devise de la société active."""
    if company_id is None:
        return "", 2
    row = (
        await session.execute(
            select(Currency.symbol, Currency.decimals)
            .join(Company, Company.currency_code == Currency.code)
            .where(Company.id == company_id)
        )
    ).first()
    if row is None:
        return "", 2
    return row[0] or "", int(row[1] or 0)


def _stock_total_subquery():
    return (
        select(func.coalesce(func.sum(StockLevel.quantity), 0))
        .where(StockLevel.product_id == Product.id, StockLevel.deleted_at.is_(None))
        .correlate(Product)
        .scalar_subquery()
    )


async def _descendant_category_ids(session: AsyncSession, ctx, category_id: int) -> list[int]:
    ids = [category_id]
    frontier = [category_id]
    while frontier:
        rows = (
            (
                await session.execute(
                    select(Category.id).where(
                        Category.parent_id.in_(frontier),
                        Category.company_id == ctx.company_id,
                        Category.deleted_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        frontier = [row for row in rows if row not in ids]
        ids.extend(frontier)
    return ids


async def _check_code_available(
    session: AsyncSession, company_id: int, code: str, *, exclude_id: int | None = None
) -> None:
    stmt = select(Product.id).where(
        Product.company_id == company_id,
        Product.code == code,
        Product.deleted_at.is_(None),
    )
    if exclude_id is not None:
        stmt = stmt.where(Product.id != exclude_id)
    if (await session.execute(stmt)).scalar_one_or_none() is not None:
        raise ProductError(f"Un article avec le code {code} existe déjà")


async def _check_barcode_available(
    session: AsyncSession, company_id: int, barcode: str | None, *, exclude_id: int | None = None
) -> None:
    if not barcode:
        return
    product_stmt = select(Product.id).where(
        Product.company_id == company_id, Product.barcode == barcode, Product.deleted_at.is_(None)
    )
    variant_stmt = select(ProductVariant.id).where(
        ProductVariant.company_id == company_id, ProductVariant.barcode == barcode, ProductVariant.deleted_at.is_(None)
    )
    if exclude_id is not None:
        product_stmt = product_stmt.where(Product.id != exclude_id)
        variant_stmt = variant_stmt.where(ProductVariant.product_id != exclude_id)
    if (await session.execute(product_stmt)).scalar_one_or_none() is not None:
        raise ProductError(f"Le code-barres {barcode} est déjà utilisé")
    if (await session.execute(variant_stmt)).scalar_one_or_none() is not None:
        raise ProductError(f"Le code-barres {barcode} est déjà utilisé par une variante")


async def _resolve_references(session: AsyncSession, company_id: int, payload) -> dict[str, Any]:
    resolved: dict[str, Any] = {}
    if getattr(payload, "category_id", None):
        category = (
            await session.execute(
                select(Category).where(
                    Category.id == payload.category_id,
                    Category.company_id == company_id,
                    Category.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if category is None:
            raise ProductError("Catégorie introuvable pour cette société")
    if getattr(payload, "tax_code_id", None):
        tax = (
            await session.execute(
                select(TaxCode).where(
                    TaxCode.id == payload.tax_code_id,
                    TaxCode.company_id == company_id,
                    TaxCode.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if tax is None:
            raise ProductError("Code de taxe introuvable pour cette société")
    if getattr(payload, "supplier_id", None):
        supplier = (
            await session.execute(
                select(Supplier.id).where(
                    Supplier.id == payload.supplier_id,
                    Supplier.company_id == company_id,
                    Supplier.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if supplier is None:
            raise ProductError("Fournisseur introuvable pour cette société")
    return resolved


# ── Lectures ───────────────────────────────────────────────────────────────


async def list_products(
    session: AsyncSession,
    ctx,
    *,
    page: int = 1,
    page_size: int = 25,
    search: str | None = None,
    category_id: int | None = None,
    include_descendants: bool = True,
    is_active: bool | None = None,
    low_stock: bool = False,
    barcode: str | None = None,
    sort: str = "name",
    order: str = "asc",
) -> tuple[list[Product], int]:
    repo = ProductRepository(session, ctx)
    stmt = repo.base_query()
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(or_(Product.code.ilike(pattern), Product.name.ilike(pattern), Product.barcode.ilike(pattern)))
    if barcode:
        stmt = stmt.where(Product.barcode == barcode.strip())
    if category_id is not None:
        ids = await _descendant_category_ids(session, ctx, category_id) if include_descendants else [category_id]
        stmt = stmt.where(Product.category_id.in_(ids))
    if is_active is not None:
        stmt = stmt.where(Product.is_active.is_(is_active))
    if low_stock:
        stmt = stmt.where(Product.stock_min.is_not(None), _stock_total_subquery() <= Product.stock_min)
    column = SORTABLE.get(sort, Product.name)
    return await repo.paginate(
        page=page,
        page_size=page_size,
        stmt=stmt,
        order_by=column.desc() if order.lower() == "desc" else column.asc(),
    )


async def get_product(session: AsyncSession, ctx, product_id: int) -> Product | None:
    return await ProductRepository(session, ctx).get(product_id)


async def find_by_barcode(session: AsyncSession, ctx, barcode: str) -> Product | None:
    """Recherche exacte pour le scan (produit ou variante)."""
    repo = ProductRepository(session, ctx)
    value = barcode.strip()
    product = (await session.execute(repo.base_query().where(Product.barcode == value))).scalars().first()
    if product is not None:
        return product
    variant = (
        (
            await session.execute(
                select(ProductVariant).where(
                    ProductVariant.company_id == ctx.company_id,
                    ProductVariant.barcode == value,
                    ProductVariant.deleted_at.is_(None),
                )
            )
        )
        .scalars()
        .first()
    )
    if variant is None:
        return None
    return await repo.get(variant.product_id)


# ── Écritures ──────────────────────────────────────────────────────────────


async def _apply_variants(session: AsyncSession, ctx, product: Product, variants: list[Any] | None) -> None:
    if variants is None:
        return
    existing = list(
        (await session.execute(select(ProductVariant).where(ProductVariant.product_id == product.id))).scalars().all()
    )
    for row in existing:
        await session.delete(row)
    await session.flush()
    for index, variant in enumerate(variants):
        code = (variant.code or f"{product.code}-{index + 1}").strip().upper()
        if variant.barcode:
            await _check_barcode_available(session, product.company_id, variant.barcode.strip(), exclude_id=product.id)
        session.add(
            ProductVariant(
                product_id=product.id,
                company_id=product.company_id,
                code=code,
                name=variant.name,
                attributes=variant.attributes,
                barcode=variant.barcode.strip() if variant.barcode else None,
                price_override=quantize_amount(variant.price_override, 2),
                is_active=variant.is_active,
            )
        )
    product.has_variants = bool(variants)
    await session.flush()


async def create_product(session: AsyncSession, ctx, payload) -> Product:
    code = payload.code.strip().upper()
    await _check_code_available(session, ctx.company_id, code)
    await _resolve_references(session, ctx.company_id, payload)

    if payload.barcode:
        barcode = barcodes.validate_barcode(payload.barcode)
    else:
        barcode = await barcodes.next_ean13(session, ctx.company_id)
    await _check_barcode_available(session, ctx.company_id, barcode)

    product = Product(
        code=code,
        name=payload.name.strip(),
        description=payload.description,
        category_id=payload.category_id,
        unit_of_measure=payload.unit_of_measure,
        purchase_price=quantize_amount(payload.purchase_price, 2),
        sale_price=quantize_amount(payload.sale_price, 2),
        sale_price_incl_tax=payload.sale_price_incl_tax,
        tax_code_id=payload.tax_code_id,
        supplier_id=payload.supplier_id,
        barcode=barcode,
        barcode_type="ean13" if barcodes.is_valid_ean13(barcode) else "code128",
        qr_payload=payload.qr_payload or barcode,
        stock_min=quantize_amount(payload.stock_min, 3),
        stock_max=quantize_amount(payload.stock_max, 3),
        stock_reorder=quantize_amount(payload.stock_reorder, 3),
        tracks_expiry=payload.tracks_expiry,
        expiry_date=payload.expiry_date,
        shelf_life_days=payload.shelf_life_days,
        is_active=payload.is_active,
        is_sold_by_unit=payload.is_sold_by_unit,
        weight=quantize_amount(payload.weight, 3),
        volume=quantize_amount(payload.volume, 3),
        notes=payload.notes,
        site_id=ctx.site_id,
    )
    repo = ProductRepository(session, ctx)
    repo.assign_scope(product)
    session.add(product)
    try:
        await session.flush()
    except IntegrityError as exc:  # index uniques partiels (course entre deux requêtes)
        await session.rollback()
        raise ProductError("Code ou code-barres déjà utilisé dans cette société") from exc
    await _apply_variants(session, ctx, product, payload.variants)
    return product


async def update_product(session: AsyncSession, ctx, product: Product, payload) -> Product:
    data = payload.model_dump(exclude_unset=True)
    variants = data.pop("variants", None)
    if data.get("code"):
        code = str(data["code"]).strip().upper()
        if code != product.code:
            await _check_code_available(session, ctx.company_id, code, exclude_id=product.id)
        data["code"] = code
    if "barcode" in data:
        raw = data.pop("barcode")
        if raw:
            barcode = barcodes.validate_barcode(str(raw))
            await _check_barcode_available(session, ctx.company_id, barcode, exclude_id=product.id)
            product.barcode = barcode
            product.barcode_type = "ean13" if barcodes.is_valid_ean13(barcode) else "code128"
        else:
            product.barcode = await barcodes.next_ean13(session, ctx.company_id)
            product.barcode_type = "ean13"
        if not product.qr_payload:
            product.qr_payload = product.barcode
    await _resolve_references(session, ctx.company_id, payload)

    for field in ("purchase_price", "sale_price", "cost_price"):
        if field in data:
            data[field] = quantize_amount(data[field], 2)
    for field in ("stock_min", "stock_max", "stock_reorder", "weight", "volume"):
        if field in data:
            data[field] = quantize_amount(data[field], 3)

    for key, value in data.items():
        if isinstance(value, str):
            value = value.strip()
        setattr(product, key, value)
    await session.flush()
    await _apply_variants(session, ctx, product, variants)
    return product


async def delete_product(session: AsyncSession, ctx, product: Product) -> None:
    product.deleted_at = datetime.now(UTC)
    product.is_active = False
    for variant in (
        (await session.execute(select(ProductVariant).where(ProductVariant.product_id == product.id))).scalars().all()
    ):
        variant.deleted_at = product.deleted_at
    await session.flush()


async def generate_barcode(session: AsyncSession, ctx, product: Product) -> str:
    barcode = await barcodes.next_ean13(session, ctx.company_id)
    await _check_barcode_available(session, ctx.company_id, barcode, exclude_id=product.id)
    product.barcode = barcode
    product.barcode_type = "ean13"
    product.qr_payload = product.qr_payload or barcode
    await session.flush()
    return barcode


# ── Images ─────────────────────────────────────────────────────────────────


async def set_product_image(
    session: AsyncSession,
    product: Product,
    data: bytes,
    *,
    storage: StorageBackend | None = None,
) -> Product:
    storage = storage or get_storage()
    processed: ProcessedImage = process_image(data)
    key, thumb_key = build_image_keys()
    storage.save(key, processed.main)
    storage.save(thumb_key, processed.thumbnail)

    previous = (product.image_key, product.image_thumbnail_key)
    product.image_key = key
    product.image_thumbnail_key = thumb_key
    product.image_content_type = processed.content_type
    await session.flush()

    for old in previous:
        if old and old != key and old != thumb_key:
            # Nettoyage best-effort : ne casse pas l'upload si l'ancien fichier a disparu.
            with contextlib.suppress(Exception):
                storage.delete(old)
    return product


async def remove_product_image(
    session: AsyncSession, product: Product, *, storage: StorageBackend | None = None
) -> Product:
    storage = storage or get_storage()
    for key in (product.image_key, product.image_thumbnail_key):
        if key:
            with contextlib.suppress(Exception):
                storage.delete(key)
    product.image_key = None
    product.image_thumbnail_key = None
    product.image_content_type = None
    await session.flush()
    return product


def image_urls(product: Product, storage: StorageBackend | None = None) -> tuple[str | None, str | None]:
    storage = storage or get_storage()
    main = storage.url(product.image_key) if product.image_key else None
    thumb = storage.url(product.image_thumbnail_key) if product.image_thumbnail_key else None
    return main, thumb
