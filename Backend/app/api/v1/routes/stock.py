"""Stock : niveaux par dépôt, journal, transferts, inventaires, alertes, valorisation."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import RequestContext, client_meta, require_permission
from app.core.database import get_session
from app.models.stock import StockTransferLine
from app.schemas.users import Page
from app.services import stock as stock_service
from app.services.audit import log_action, serialize_details

router = APIRouter(prefix="/stock", tags=["stock"])

PERM = {
    "view": "stock:view",
    "view_costs": "stock:view_costs",
    "create": "stock:create",
    "adjust": "stock:adjust",
    "validate": "stock:validate",
    "cancel": "stock:cancel",
    "export": "stock:export",
}


# ── Schémas ───────────────────────────────────────────────────────────────


class MovementLineIn(BaseModel):
    product_id: int
    quantity: float = Field(..., gt=0, allow_inf_nan=False)


class TransferCreateIn(BaseModel):
    from_warehouse_id: int
    to_warehouse_id: int
    lines: list[MovementLineIn]
    notes: str | None = None


class TransferReceiveIn(BaseModel):
    received: dict[int, float] = Field(default_factory=dict)


class CountCreateIn(BaseModel):
    warehouse_id: int
    product_ids: list[int] | None = None
    notes: str | None = None


class CountEntryIn(BaseModel):
    line_id: int
    counted_quantity: float = Field(allow_inf_nan=False)


# ── Niveaux et alertes ────────────────────────────────────────────────────


@router.get("/levels", response_model=Page[dict], summary="Niveaux de stock par dépôt")
async def list_levels(
    warehouse_id: int | None = None,
    search: str | None = None,
    low_stock: bool = False,
    page: int = 1,
    page_size: int = 25,
    sort: str = "name",
    order: str = "asc",
    ctx: RequestContext = Depends(require_permission(PERM["view"])),
    session: AsyncSession = Depends(get_session),
) -> Page[dict]:
    items, total = await stock_service.list_levels(
        session,
        ctx,
        warehouse_id=warehouse_id,
        search=search,
        low_stock=low_stock,
        page=page,
        page_size=page_size,
        sort=sort,
        order=order,
        include_costs=ctx.has(PERM["view_costs"]),
    )
    return Page[dict](
        items=items, total=total, page=page, page_size=page_size, pages=(total + page_size - 1) // page_size
    )


@router.get("/dashboard", summary="Tableau de bord stock")
async def dashboard(
    ctx: RequestContext = Depends(require_permission(PERM["view"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    data = await stock_service.dashboard(session, ctx)
    if not ctx.has(PERM["view_costs"]):
        data.pop("total_value", None)
    return data


@router.get("/alerts", summary="Alertes : stock bas, rupture, péremption proche")
async def alerts(
    expiry_days: int = Query(default=30, ge=1, le=365),
    ctx: RequestContext = Depends(require_permission(PERM["view"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    data = await stock_service.alerts(session, ctx, expiry_days=expiry_days)
    data["expiry_days"] = expiry_days
    return data


@router.get("/valuation", summary="Valorisation du stock (courante ou à une date)")
async def valuation(
    warehouse_id: int | None = None,
    at: date | None = None,
    ctx: RequestContext = Depends(require_permission(PERM["view_costs"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await stock_service.valuation(session, ctx, warehouse_id=warehouse_id, at=at)


# ── Historique ────────────────────────────────────────────────────────────


@router.get("/movements", response_model=Page[dict], summary="Historique des mouvements (filtres + pagination)")
async def list_movements(
    product_id: int | None = None,
    warehouse_id: int | None = None,
    movement_type: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 50,
    ctx: RequestContext = Depends(require_permission(PERM["view"])),
    session: AsyncSession = Depends(get_session),
) -> Page[dict]:
    if movement_type and movement_type not in stock_service.MOVEMENT_TYPES:
        raise HTTPException(status_code=400, detail="Type de mouvement inconnu")
    items, total = await stock_service.list_movements(
        session,
        ctx,
        product_id=product_id,
        warehouse_id=warehouse_id,
        movement_type=movement_type,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
        include_costs=ctx.has(PERM["view_costs"]),
    )
    return Page[dict](
        items=items, total=total, page=page, page_size=page_size, pages=(total + page_size - 1) // page_size
    )


# ── Transferts ────────────────────────────────────────────────────────────


@router.post("/transfers", response_model=Page[dict], status_code=201, summary="Créer un transfert (brouillon)")
async def create_transfer(
    payload: TransferCreateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission(PERM["create"])),
    session: AsyncSession = Depends(get_session),
) -> dict:

    transfer = await stock_service.create_transfer(
        session,
        ctx,
        from_warehouse_id=payload.from_warehouse_id,
        to_warehouse_id=payload.to_warehouse_id,
        lines=payload.lines,
    )
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="stock.transfer_created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="stock_transfer",
        resource_id=transfer.id,
        description=f"Création du transfert {transfer.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return {"id": transfer.id, "code": transfer.code, "status": transfer.status}


@router.post("/transfers/{transfer_id}/ship", summary="Expédier un transfert (sortie de stock)")
async def ship_transfer(
    transfer_id: int,
    request: Request,
    ctx: RequestContext = Depends(require_permission(PERM["create"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    transfer = await stock_service.get_transfer(session, ctx, transfer_id)
    if transfer is None:
        raise HTTPException(status_code=404, detail="Transfert introuvable")
    transfer = await stock_service.ship_transfer(session, ctx, transfer)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="stock.transfer_shipped",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="stock_transfer",
        resource_id=transfer.id,
        description=f"Expédition du transfert {transfer.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return {"code": transfer.code, "status": transfer.status}


@router.post("/transfers/{transfer_id}/receive", summary="Réception d'un transfert (avec écart)")
async def receive_transfer(
    transfer_id: int,
    payload: TransferReceiveIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission(PERM["validate"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    from app.models.stock import StockTransfer

    transfer = await session.get(StockTransfer, transfer_id)
    if transfer is None:
        raise HTTPException(status_code=404, detail="Transfert introuvable")
    if payload.received:
        received = {int(key): stock_service.q_qty(value) for key, value in payload.received.items()}
    else:
        received = None
    transfer = await stock_service.receive_transfer(session, ctx, transfer, received)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="stock.transfer_received",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="stock_transfer",
        resource_id=transfer.id,
        description=f"Réception du transfert {transfer.code} (écart calculé)",
        ip_address=ip,
        user_agent=user_agent,
        details=serialize_details({"received": list((payload.received or {}).keys())}),
    )
    await session.commit()
    return {"code": transfer.code, "status": transfer.status}


@router.get("/transfers/{transfer_id}", summary="Détail d'un transfert")
async def get_transfer_detail(
    transfer_id: int,
    ctx: RequestContext = Depends(require_permission(PERM["view"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    from app.models.stock import StockTransfer

    transfer = await session.get(StockTransfer, transfer_id)
    if transfer is None or transfer.company_id != ctx.company_id:
        raise HTTPException(status_code=404, detail="Transfert introuvable")
    from sqlalchemy import select

    from app.models.product import Product

    rows = (
        await session.execute(
            select(StockTransferLine, Product)
            .where(StockTransferLine.transfer_id == transfer_id)
            .join(Product, Product.id == StockTransferLine.product_id)
            .order_by(StockTransferLine.id)
        )
    ).all()
    lines = [
        {
            "line_id": line.id,
            "product_id": product.id,
            "product_code": product.code,
            "product_name": product.name,
            "quantity": line.quantity,
            "quantity_shipped": line.quantity_shipped,
            "quantity_received": line.quantity_received,
            "unit_cost": line.unit_cost,
            "discrepancy": line.discrepancy,
        }
        for line, product in rows
    ]
    return {
        "id": transfer.id,
        "code": transfer.code,
        "status": transfer.status,
        "from_warehouse_id": transfer.from_warehouse_id,
        "to_warehouse_id": transfer.to_warehouse_id,
        "created_at": transfer.created_at,
        "shipped_at": transfer.shipped_at,
        "received_at": transfer.received_at,
        "lines": lines,
    }


# ── Inventaires ───────────────────────────────────────────────────────────


@router.post("/counts", response_model=dict, status_code=201, summary="Créer une session d'inventaire")
async def create_count(
    payload: CountCreateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission(PERM["create"])),
    session: AsyncSession = Depends(get_session),
) -> dict:

    count = await stock_service.create_count(
        session,
        ctx,
        warehouse_id=payload.warehouse_id,
        product_ids=payload.product_ids,
        notes=payload.notes,
    )
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="stock.count_created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="stock_count",
        resource_id=count.id,
        description=f"Début de comptage {count.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return {"id": count.id, "code": count.code, "status": count.status, "lines": count.lines}


@router.put("/counts/{count_id}/quantities", summary="Saisir les quantités comptées")
async def set_counted(
    count_id: int,
    entries: list[CountEntryIn],
    request: Request,
    ctx: RequestContext = Depends(require_permission(PERM["create"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    from app.models.stock import StockCount

    count = await session.get(StockCount, count_id)
    if count is None or count.company_id != ctx.company_id:
        raise HTTPException(status_code=404, detail="Inventaire introuvable")
    await stock_service.set_counted_quantities(session, count, entries)
    await session.commit()
    return {"id": count.id, "status": count.status, "lines": count.lines}


@router.post("/counts/{count_id}/validate", summary="Valider l'inventaire (génère les ajustements)")
async def validate_count(
    count_id: int,
    request: Request,
    ctx: RequestContext = Depends(require_permission(PERM["validate"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    from app.models.stock import StockCount

    count = await session.get(StockCount, count_id)
    if count is None or count.company_id != ctx.company_id:
        raise HTTPException(status_code=404, detail="Inventaire introuvable")
    count = await stock_service.validate_count(session, ctx, count)
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="stock.count_validated",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="stock_count",
        resource_id=count.id,
        description=f"Validation de l'inventaire {count.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return {"id": count.id, "code": count.code, "status": count.status, "validated_at": count.validated_at}


# ── Ajustement manuel ─────────────────────────────────────────────────────


class AdjustmentIn(BaseModel):
    product_id: int
    warehouse_id: int
    quantity: float = Field(allow_inf_nan=False, description="Écart signé (+ = entrée, - = sortie)")
    unit_cost: float | None = None
    notes: str | None = None


@router.post("/adjustments", response_model=dict, status_code=201, summary="Ajustement manuel de stock")
async def create_adjustment(
    payload: AdjustmentIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission(PERM["adjust"])),
    session: AsyncSession = Depends(get_session),
) -> dict:
    level, movement = await stock_service.apply_movement(
        session,
        ctx,
        product_id=payload.product_id,
        warehouse_id=payload.warehouse_id,
        movement_type="adjustment",
        quantity=payload.quantity,
        unit_cost=payload.unit_cost,
        source_type="adjustment",
        source_id=None,
        reference=payload.notes,
        notes=payload.notes,
    )
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="stock.adjustment",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        resource_type="stock_movement",
        resource_id=movement.id,
        description=f"Ajustement de stock {movement.reference or ''}".strip(),
        details=serialize_details({"product_id": payload.product_id, "quantity": str(payload.quantity)}),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return {
        "movement_id": movement.id,
        "quantity_before": movement.quantity_before,
        "quantity_after": movement.quantity_after,
        "level": {"quantity": level.quantity, "average_cost": level.average_cost},
    }
