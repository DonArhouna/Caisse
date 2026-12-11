"""Articles : liste paginée, CRUD, scan, image, codes-barres/QR, étiquettes, import/export."""

from __future__ import annotations

import logging
from decimal import Decimal

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import RequestContext, client_meta, require_permission
from app.core.config import settings
from app.core.database import get_session
from app.models.organization import Company
from app.models.product import Product
from app.models.stock import StockLevel
from app.schemas.catalog import (
    LabelItemIn,
    LabelsIn,
    ProductIn,
    ProductOut,
    ProductUpdateIn,
    ProductVariantOut,
)
from app.schemas.users import Page
from app.services import catalog_io
from app.services import jobs as jobs_service
from app.services import products as products_service
from app.services.audit import log_action, serialize_details
from app.services.barcodes import BarcodeError
from app.services.images import ImageValidationError
from app.services.labels import DEFAULT_SHEET_FORMAT, SHEET_FORMATS, LabelData, render_labels_pdf
from app.services.storage import StorageBackend, get_storage
from app.utils.barcode import generate_barcode_png, generate_barcode_svg, generate_qr_code, generate_qr_svg
from app.utils.format import format_money, quantize_amount

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/products", tags=["products"])


async def _stock_totals(session: AsyncSession, product_ids: list[int]) -> dict[int, Decimal]:
    if not product_ids:
        return {}
    rows = (
        await session.execute(
            select(StockLevel.product_id, func.coalesce(func.sum(StockLevel.quantity), 0))
            .where(StockLevel.product_id.in_(product_ids), StockLevel.deleted_at.is_(None))
            .group_by(StockLevel.product_id)
        )
    ).all()
    return {product_id: Decimal(str(quantity or 0)) for product_id, quantity in rows}


def _out(
    product: Product,
    *,
    storage: StorageBackend | None = None,
    stock_quantity: Decimal | None = None,
    variants: list | None = None,
    include_costs: bool = True,
) -> ProductOut:
    storage = storage or get_storage()
    main_url, thumb_url = products_service.image_urls(product, storage)
    return ProductOut(
        id=product.id,
        code=product.code,
        name=product.name,
        description=product.description,
        category_id=product.category_id,
        image_url=main_url,
        image_thumbnail_url=thumb_url,
        barcode=product.barcode,
        barcode_type=product.barcode_type,
        qr_payload=product.qr_payload,
        unit_of_measure=product.unit_of_measure,
        purchase_price=product.purchase_price if include_costs else None,
        sale_price=product.sale_price,
        sale_price_incl_tax=product.sale_price_incl_tax,
        tax_code_id=product.tax_code_id,
        supplier_id=product.supplier_id,
        stock_min=product.stock_min,
        stock_max=product.stock_max,
        stock_reorder=product.stock_reorder,
        stock_quantity=stock_quantity,
        tracks_expiry=product.tracks_expiry,
        expiry_date=product.expiry_date,
        shelf_life_days=product.shelf_life_days,
        has_variants=product.has_variants,
        is_active=product.is_active,
        is_sold_by_unit=product.is_sold_by_unit,
        weight=product.weight,
        volume=product.volume,
        notes=product.notes,
        created_at=product.created_at,
        updated_at=product.updated_at,
        variants=[ProductVariantOut.model_validate(v) for v in (variants or []) if v.deleted_at is None],
    )


async def _product_or_404(session: AsyncSession, ctx: RequestContext, product_id: int) -> Product:
    product = await products_service.get_product(session, ctx, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Article introuvable")
    return product


# ── Liste / scan ───────────────────────────────────────────────────────────


@router.get("", response_model=Page[ProductOut], summary="Lister les articles (pagination, tri, filtres)")
async def list_products(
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
    ctx: RequestContext = Depends(require_permission("products:view")),
    session: AsyncSession = Depends(get_session),
) -> Page[ProductOut]:
    products, total = await products_service.list_products(
        session,
        ctx,
        page=page,
        page_size=page_size,
        search=search,
        category_id=category_id,
        include_descendants=include_descendants,
        is_active=is_active,
        low_stock=low_stock,
        barcode=barcode,
        sort=sort,
        order=order,
    )
    totals = await _stock_totals(session, [p.id for p in products])
    pages = (total + page_size - 1) // page_size if page_size else 0
    return Page[ProductOut](
        items=[_out(p, stock_quantity=totals.get(p.id), include_costs=ctx.has("stock:view_costs")) for p in products],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


@router.get("/scan", response_model=ProductOut, summary="Recherche par code-barres exact (scan)")
async def scan(
    code: str = Query(..., min_length=1, max_length=50),
    ctx: RequestContext = Depends(require_permission("products:view")),
    session: AsyncSession = Depends(get_session),
) -> ProductOut:
    product = await products_service.find_by_barcode(session, ctx, code)
    if product is None:
        raise HTTPException(status_code=404, detail="Aucun article pour ce code-barres")
    totals = await _stock_totals(session, [product.id])
    variants = await products_service.variants_for(session, [product.id])
    return _out(
        product,
        stock_quantity=totals.get(product.id),
        variants=variants.get(product.id),
        include_costs=ctx.has("stock:view_costs"),
    )


@router.get("/sheet-formats", summary="Planches d'étiquettes disponibles")
async def list_sheet_formats(
    _: RequestContext = Depends(require_permission("products:view")),
) -> list[dict]:
    return [
        {"code": fmt.code, "description": fmt.description, "columns": fmt.columns, "rows": fmt.rows}
        for fmt in SHEET_FORMATS.values()
    ]


# ── Export / import ────────────────────────────────────────────────────────


async def _export_rows(session: AsyncSession, ctx: RequestContext, *, category_id: int | None, search: str | None):
    products, _total = await products_service.list_products(
        session, ctx, page=1, page_size=10000, search=search, category_id=category_id
    )
    return await catalog_io.products_to_rows(session, products, include_costs=ctx.has("stock:view_costs"))


@router.get("/export.csv", summary="Export CSV des articles")
async def export_csv(
    search: str | None = None,
    category_id: int | None = None,
    ctx: RequestContext = Depends(require_permission("products:export")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    rows = await _export_rows(session, ctx, category_id=category_id, search=search)
    content = catalog_io.rows_to_csv(rows)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="articles.csv"'},
    )


@router.get("/export.xlsx", summary="Export Excel des articles")
async def export_xlsx(
    search: str | None = None,
    category_id: int | None = None,
    ctx: RequestContext = Depends(require_permission("products:export")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    rows = await _export_rows(session, ctx, category_id=category_id, search=search)
    content = catalog_io.rows_to_xlsx(rows)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="articles.xlsx"'},
    )


@router.post("/import", summary="Importer des articles (CSV/Excel) avec rapport d'erreurs")
async def import_products(
    request: Request,
    file: UploadFile = File(...),
    partial: bool = False,
    ctx: RequestContext = Depends(require_permission("products:create")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    # Lecture bornée : on refuse sans charger un fichier démesuré en mémoire.
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail=f"Fichier trop volumineux (max {settings.max_upload_size_mb} Mo)")
    try:
        report = await catalog_io.import_products(session, ctx, content, file.filename or "import.csv", partial=partial)
    except catalog_io.ImportError_ as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not report.ok and not partial:
        await session.rollback()
    else:
        ip, user_agent = client_meta(request)
        await log_action(
            session,
            action="products.imported",
            actor_user_id=ctx.user.id,
            company_id=ctx.company_id,
            resource_type="product",
            description=f"Import catalogue : {report.created} créé(s), {report.updated} mis à jour",
            details=serialize_details({"errors": len(report.errors)}),
            ip_address=ip,
            user_agent=user_agent,
        )
        await session.commit()
    return report.as_dict()


# ── Étiquettes ─────────────────────────────────────────────────────────────


async def _label_payload(session: AsyncSession, ctx: RequestContext, payload: LabelsIn) -> tuple[list[LabelData], str]:
    symbol, decimals = await catalog_io.company_currency(session, ctx.company_id)
    labels: list[LabelData] = []
    for item in payload.items:
        product = await _product_or_404(session, ctx, item.product_id)
        price_text = format_money(product.sale_price, symbol=symbol, decimals=decimals)
        label = LabelData(
            name=product.name,
            price_text=price_text,
            barcode=product.barcode or product.code,
            sku=product.code,
            barcode_type=product.barcode_type,
        )
        labels.extend([label] * item.quantity)

    sheet = payload.sheet_format
    if sheet is None and ctx.company_id is not None:
        company = await session.get(Company, ctx.company_id)
        sheet = company.label_sheet_format if company else None
    return labels, sheet or DEFAULT_SHEET_FORMAT


@router.post("/labels.pdf", summary="Générer une planche d'étiquettes PDF")
async def labels_pdf(
    payload: LabelsIn,
    ctx: RequestContext = Depends(require_permission("products:export")),
    session: AsyncSession = Depends(get_session),
):
    labels, sheet = await _label_payload(session, ctx, payload)
    total = len(labels)

    # Génération lourde : déléguée à arq (202 + job_id suivi via GET /jobs/{id}).
    if total > settings.labels_async_threshold:
        job = await jobs_service.create_job(
            session,
            job_type="labels_pdf",
            owner_user_id=ctx.user.id,
            company_id=ctx.company_id or 0,
            params={"labels": total, "sheet": sheet},
        )
        await session.commit()
        try:
            pool = await create_pool(RedisSettings.from_dsn(settings.arq_redis_url))
            await pool.enqueue_job(
                "generate_labels_job",
                str(job.id),
                [
                    {
                        "name": label.name,
                        "price_text": label.price_text,
                        "barcode": label.barcode,
                        "sku": label.sku,
                    }
                    for label in labels
                ],
                sheet,
            )
            await pool.aclose()
            return JSONResponse(
                status_code=202,
                content={
                    "job_id": str(job.id),
                    "labels": total,
                    "mode": "async",
                    "status_url": f"{settings.api_prefix}/jobs/{job.id}",
                },
            )
        except Exception as exc:  # Redis indisponible → repli synchrone
            logger.warning("File arq indisponible, génération synchrone des étiquettes : %s", exc)
            await jobs_service.mark_failed(session, job, "File arq indisponible")
            await session.commit()

    pdf = render_labels_pdf(labels, sheet=sheet)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="etiquettes.pdf"'},
    )


# ── CRUD ───────────────────────────────────────────────────────────────────


@router.post("", response_model=ProductOut, status_code=201, summary="Créer un article")
async def create_product(
    payload: ProductIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("products:create")),
    session: AsyncSession = Depends(get_session),
) -> ProductOut:
    try:
        product = await products_service.create_product(session, ctx, payload)
    except (products_service.ProductError, BarcodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="products.created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="product",
        resource_id=product.id,
        description=f"Création de l'article {product.code}",
        details=serialize_details({"code": product.code, "barcode": product.barcode}),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    variants = await products_service.variants_for(session, [product.id])
    return _out(product, variants=variants.get(product.id), include_costs=ctx.has("stock:view_costs"))


@router.get("/{product_id}", response_model=ProductOut, summary="Détails d'un article")
async def get_product(
    product_id: int,
    ctx: RequestContext = Depends(require_permission("products:view")),
    session: AsyncSession = Depends(get_session),
) -> ProductOut:
    product = await _product_or_404(session, ctx, product_id)
    totals = await _stock_totals(session, [product.id])
    variants = await products_service.variants_for(session, [product.id])
    return _out(
        product,
        stock_quantity=totals.get(product.id),
        variants=variants.get(product.id),
        include_costs=ctx.has("stock:view_costs"),
    )


@router.patch("/{product_id}", response_model=ProductOut, summary="Modifier un article")
async def update_product(
    product_id: int,
    payload: ProductUpdateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("products:update")),
    session: AsyncSession = Depends(get_session),
) -> ProductOut:
    product = await _product_or_404(session, ctx, product_id)
    if not ctx.has("stock:view_costs"):
        # Sans droit coûts, le formulaire ne voit pas le prix d'achat : on
        # conserve la valeur existante au lieu de l'écraser avec null.
        payload.purchase_price = product.purchase_price
    try:
        await products_service.update_product(session, ctx, product, payload)
    except (products_service.ProductError, BarcodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="products.updated",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="product",
        resource_id=product.id,
        description=f"Modification de l'article {product.code}",
        details=serialize_details(payload.model_dump(exclude_unset=True, mode="json")),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    variants = await products_service.variants_for(session, [product.id])
    return _out(product, variants=variants.get(product.id), include_costs=ctx.has("stock:view_costs"))


@router.delete("/{product_id}", status_code=204, summary="Supprimer un article (soft delete)")
async def delete_product(
    product_id: int,
    request: Request,
    ctx: RequestContext = Depends(require_permission("products:delete")),
    session: AsyncSession = Depends(get_session),
) -> None:
    product = await _product_or_404(session, ctx, product_id)
    await products_service.delete_product(session, ctx, product)
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="products.deleted",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="product",
        resource_id=product.id,
        description=f"Suppression de l'article {product.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()


# ── Image ──────────────────────────────────────────────────────────────────


@router.post("/{product_id}/image", response_model=ProductOut, summary="Téléverser l'image d'un article")
async def upload_product_image(
    product_id: int,
    request: Request,
    file: UploadFile = File(...),
    ctx: RequestContext = Depends(require_permission("products:update")),
    session: AsyncSession = Depends(get_session),
) -> ProductOut:
    product = await _product_or_404(session, ctx, product_id)
    content = await file.read()
    try:
        await products_service.set_product_image(session, product, content)
    except ImageValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="products.image_uploaded",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        resource_type="product",
        resource_id=product.id,
        description=f"Image mise à jour pour {product.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    variants = await products_service.variants_for(session, [product.id])
    return _out(product, variants=variants.get(product.id), include_costs=ctx.has("stock:view_costs"))


@router.delete("/{product_id}/image", response_model=ProductOut, summary="Supprimer l'image d'un article")
async def delete_product_image(
    product_id: int,
    ctx: RequestContext = Depends(require_permission("products:update")),
    session: AsyncSession = Depends(get_session),
) -> ProductOut:
    product = await _product_or_404(session, ctx, product_id)
    await products_service.remove_product_image(session, product)
    await session.commit()
    variants = await products_service.variants_for(session, [product.id])
    return _out(product, variants=variants.get(product.id), include_costs=ctx.has("stock:view_costs"))


@router.get("/{product_id}/image", summary="Image de l'article (isolation société)")
async def get_product_image(
    product_id: int,
    size: str = Query("full", pattern="^(full|thumb)$"),
    ctx: RequestContext = Depends(require_permission("products:view")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Sert l'image **via une route authentifiée et filtrée par société**.

    `/media/{clé}` reste public (balises `<img>`, cache long) mais repose sur des
    clés UUID non devinables ; cette route est la garantie d'isolation : un
    utilisateur d'une autre société reçoit 404, même avec l'identifiant exact.
    """
    product = await _product_or_404(session, ctx, product_id)
    key = product.image_thumbnail_key if size == "thumb" else product.image_key
    if not key:
        raise HTTPException(status_code=404, detail="Aucune image pour cet article")
    try:
        content = get_storage().read(key)
    except Exception as exc:  # fichier supprimé du disque
        raise HTTPException(status_code=404, detail="Image introuvable") from exc
    return Response(
        content=content,
        media_type=product.image_content_type or "image/jpeg",
        headers={
            "Cache-Control": "private, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )


# ── Codes-barres / QR ──────────────────────────────────────────────────────


@router.post("/{product_id}/barcode", response_model=ProductOut, summary="Générer un EAN-13 interne")
async def generate_barcode(
    product_id: int,
    ctx: RequestContext = Depends(require_permission("products:update")),
    session: AsyncSession = Depends(get_session),
) -> ProductOut:
    product = await _product_or_404(session, ctx, product_id)
    try:
        await products_service.generate_barcode(session, ctx, product)
    except BarcodeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await session.commit()
    return _out(product, include_costs=ctx.has("stock:view_costs"))


def _barcode_value(product: Product) -> str:
    return product.barcode or product.code


@router.get("/{product_id}/barcode.png", summary="Code-barres PNG")
async def barcode_png(
    product_id: int,
    ctx: RequestContext = Depends(require_permission("products:view")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    product = await _product_or_404(session, ctx, product_id)
    content = generate_barcode_png(_barcode_value(product), product.barcode_type)
    return Response(content=content, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/{product_id}/barcode.svg", summary="Code-barres SVG")
async def barcode_svg(
    product_id: int,
    ctx: RequestContext = Depends(require_permission("products:view")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    product = await _product_or_404(session, ctx, product_id)
    content = generate_barcode_svg(_barcode_value(product), product.barcode_type)
    return Response(content=content, media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


def _qr_value(product: Product) -> str:
    return product.qr_payload or _barcode_value(product)


@router.get("/{product_id}/qrcode.png", summary="QR code PNG")
async def qrcode_png(
    product_id: int,
    ctx: RequestContext = Depends(require_permission("products:view")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    product = await _product_or_404(session, ctx, product_id)
    return Response(content=generate_qr_code(_qr_value(product)), media_type="image/png")


@router.get("/{product_id}/qrcode.svg", summary="QR code SVG")
async def qrcode_svg(
    product_id: int,
    ctx: RequestContext = Depends(require_permission("products:view")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    product = await _product_or_404(session, ctx, product_id)
    return Response(content=generate_qr_svg(_qr_value(product)), media_type="image/svg+xml")


__all__ = ["LabelItemIn", "quantize_amount", "router"]
