"""Caisse : registres, sessions, mouvements, clôture, rapport Z et export PDF.

Une route fixe est déclarée avant toute route paramétrée qu'elle pourrait masquer
(`/cash/z-reports/pdf/{session_id}` avant `/cash/z-reports/{session_id}`).
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import RequestContext, client_meta, require_permission
from app.core.database import get_session
from app.models.cash import CashZReport
from app.models.organization import CashRegister, Company, Site
from app.models.users import User
from app.schemas.cash import (
    CashMovementIn,
    CashRegisterCreateIn,
    CashRegisterUpdateIn,
    CashSessionCloseIn,
    CashSessionOpenIn,
)
from app.services import cash as cash_service
from app.services.audit import log_action, serialize_details
from app.services.z_report_pdf import render_z_report_pdf

router = APIRouter(tags=["caisse"])


def _handle(error: cash_service.CashError) -> HTTPException:
    if isinstance(error, cash_service.CashPermissionError):
        return HTTPException(status_code=403, detail=str(error))
    if "introuvable" in str(error):
        return HTTPException(status_code=404, detail=str(error))
    return HTTPException(status_code=409, detail=str(error))


def _register_payload(register: CashRegister) -> dict:
    return {
        "id": register.id,
        "code": register.code,
        "site_id": register.site_id,
        "name": register.name,
        "default_warehouse_id": register.default_warehouse_id,
        "opening_balance": str(register.opening_balance),
        "is_active": register.is_active,
        "receipt_printer_type": register.receipt_printer_type,
        "receipt_print_width_mm": register.receipt_print_width_mm,
        "logo_id": register.logo_id,
        "settings": register.settings,
    }


def _movement_payload(movement) -> dict:
    return {
        "id": movement.id,
        "session_id": movement.session_id,
        "movement_type": movement.movement_type,
        "amount": movement.amount,
        "reason": movement.reason,
        "user_id": movement.user_id,
        "created_at": movement.created_at,
    }


async def _blind(ctx: RequestContext, session: AsyncSession, company_id: int) -> bool:
    return await cash_service.blind_closing_enabled(session, company_id)


def _hidden(ctx: RequestContext, blind: bool, cash_session) -> bool:
    """Le théorique est masqué côté API pour un caissier, avant la saisie du compté."""
    return blind and cash_session.status == "open" and not ctx.has("cash:view_all")


# ── Registres (routes fixes) ────────────────────────────────────────────────


@router.post("/cash/registers", status_code=201, summary="Créer une caisse")
async def create_register(
    payload: CashRegisterCreateIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("settings:update")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        register = await cash_service.create_register(session, ctx, payload)
    except cash_service.CashError as error:
        raise _handle(error) from error
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="cash.register_created",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=register.site_id,
        resource_type="cash_register",
        resource_id=register.id,
        description=f"Création de la caisse {register.code}",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return _register_payload(register)


@router.get("/cash/registers", summary="Lister les caisses")
async def list_registers(
    ctx: RequestContext = Depends(require_permission("cash:view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    rows = await cash_service.list_registers(session, ctx)
    return {"items": [_register_payload(row) for row in rows], "total": len(rows)}


@router.get("/cash/registers/{register_id}", summary="Détail d'une caisse")
async def get_register(
    register_id: int,
    ctx: RequestContext = Depends(require_permission("cash:view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        register = await cash_service.get_register(session, ctx, register_id)
    except cash_service.CashError as error:
        raise _handle(error) from error
    return _register_payload(register)


@router.patch("/cash/registers/{register_id}", summary="Modifier une caisse")
async def update_register(
    register_id: int,
    payload: CashRegisterUpdateIn,
    ctx: RequestContext = Depends(require_permission("settings:update")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        register = await cash_service.get_register(session, ctx, register_id)
        register = await cash_service.update_register(session, ctx, register, payload)
    except cash_service.CashError as error:
        raise _handle(error) from error
    await session.commit()
    return _register_payload(register)


@router.delete("/cash/registers/{register_id}", status_code=204, summary="Supprimer une caisse (soft delete)")
async def delete_register(
    register_id: int,
    ctx: RequestContext = Depends(require_permission("settings:update")),
    session: AsyncSession = Depends(get_session),
) -> None:
    try:
        register = await cash_service.get_register(session, ctx, register_id)
        await cash_service.delete_register(session, ctx, register)
    except cash_service.CashError as error:
        raise _handle(error) from error
    await session.commit()


# ── Sessions ───────────────────────────────────────────────────────────────


@router.post("/cash/sessions", status_code=201, summary="Ouvrir une session de caisse")
async def open_session(
    payload: CashSessionOpenIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("cash:open")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        cash_session, decimals = await cash_service.open_session(session, ctx, payload)
    except cash_service.CashError as error:
        raise _handle(error) from error
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="cash.session_opened",
        actor_user_id=ctx.user.id,
        company_id=cash_session.company_id,
        site_id=cash_session.site_id,
        resource_type="cash_session",
        resource_id=cash_session.id,
        description=f"Ouverture de la session {cash_session.code}",
        details=serialize_details({"opening_balance": cash_session.opening_balance_actual}),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    blind = await _blind(ctx, session, cash_session.company_id)
    return cash_service.session_payload(cash_session, decimals, hide_theoretical=_hidden(ctx, blind, cash_session))


@router.get("/cash/sessions", summary="Historique des sessions (filtres, pagination serveur)")
async def list_sessions(
    cash_register_id: int | None = None,
    user_id: int | None = None,
    status: str | None = Query(default=None, pattern="^(open|closed)$"),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=cash_service.MAX_PAGE_SIZE),
    ctx: RequestContext = Depends(require_permission("cash:view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    rows, total, decimals = await cash_service.list_sessions(
        session,
        ctx,
        cash_register_id=cash_register_id,
        user_id=user_id,
        status=status,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
    blind = await _blind(ctx, session, int(ctx.company_id)) if ctx.company_id else False
    return {
        "items": [
            cash_service.session_payload(row, decimals, hide_theoretical=_hidden(ctx, blind, row)) for row in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


@router.get("/cash/sessions/{session_id}/movements", summary="Mouvements d'une session")
async def list_movements(
    session_id: int,
    ctx: RequestContext = Depends(require_permission("cash:view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        rows = await cash_service.list_movements(session, ctx, session_id)
    except cash_service.CashError as error:
        raise _handle(error) from error
    return {"items": [_movement_payload(row) for row in rows], "total": len(rows)}


@router.post("/cash/sessions/{session_id}/movements", status_code=201, summary="Entrée ou sortie de caisse")
async def create_movement(
    session_id: int,
    payload: CashMovementIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("cash:movement")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        movement = await cash_service.add_movement(session, ctx, session_id, payload)
    except cash_service.CashError as error:
        raise _handle(error) from error
    await session.commit()
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="cash.movement_created",
        actor_user_id=ctx.user.id,
        company_id=movement.company_id,
        site_id=movement.site_id,
        resource_type="cash_movement",
        resource_id=movement.id,
        description=f"Mouvement {movement.movement_type} de caisse",
        details=serialize_details({"amount": movement.amount, "reason": movement.reason}),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return _movement_payload(movement)


@router.post("/cash/sessions/{session_id}/close", summary="Clôturer une session et créer le rapport Z")
async def close_session(
    session_id: int,
    payload: CashSessionCloseIn,
    request: Request,
    ctx: RequestContext = Depends(require_permission("cash:close")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        cash_session, report, decimals = await cash_service.close_session(session, ctx, session_id, payload)
    except cash_service.CashError as error:
        raise _handle(error) from error
    ip, user_agent = client_meta(request)
    await log_action(
        session,
        action="cash.session_closed",
        actor_user_id=ctx.user.id,
        company_id=cash_session.company_id,
        site_id=cash_session.site_id,
        resource_type="cash_session",
        resource_id=cash_session.id,
        description=f"Fermeture de la session {cash_session.code} — rapport Z {report.number}",
        details=serialize_details(
            {
                "counted": report.counted_cash,
                "theoretical": report.theoretical_cash,
                "difference": report.difference,
            }
        ),
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.commit()
    return {
        "session": cash_service.session_payload(cash_session, decimals, hide_theoretical=False),
        "z_report": cash_service.z_report_payload(report),
    }


@router.get("/cash/sessions/{session_id}/z-report", summary="Rapport Z d'une session (JSON)")
async def get_session_z_report(
    session_id: int,
    ctx: RequestContext = Depends(require_permission("cash:view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        report = await cash_service.get_z_report(session, ctx, session_id)
    except cash_service.CashError as error:
        raise _handle(error) from error
    return cash_service.z_report_payload(report)


@router.get("/cash/sessions/{session_id}", summary="Détail d'une session")
async def get_session_detail(
    session_id: int,
    ctx: RequestContext = Depends(require_permission("cash:view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        cash_session, decimals = await cash_service.get_session(session, ctx, session_id)
    except cash_service.CashError as error:
        raise _handle(error) from error
    blind = await _blind(ctx, session, cash_session.company_id)
    hidden = _hidden(ctx, blind, cash_session)
    payload = cash_service.session_payload(cash_session, decimals, hide_theoretical=hidden)
    if cash_session.status == "open" and not hidden:
        values = await cash_service.totals(session, cash_session, decimals)
        payload["theoretical_cash"] = str(values["theoretical_cash"])
    return payload


# ── Rapport Z : PDF (fixe) puis JSON (paramétré) ───────────────────────────


@router.get("/cash/z-reports/pdf/{session_id}", summary="Exporter le rapport Z en PDF")
async def export_z_report_pdf(
    session_id: int,
    ctx: RequestContext = Depends(require_permission("cash:export")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    try:
        report = await cash_service.get_z_report(session, ctx, session_id)
    except cash_service.CashError as error:
        raise _handle(error) from error
    company = await session.get(Company, report.company_id)
    site = await session.get(Site, report.site_id)
    register = await session.get(CashRegister, report.cash_register_id)
    cashier = await session.get(User, report.cashier_id)
    closed_by = await session.get(User, report.closed_by_id)
    decimals = await cash_service.currency_decimals(session, report.company_id)
    pdf = render_z_report_pdf(
        report,
        company_name=company.name if company else None,
        site_name=site.name if site else None,
        register_name=register.name if register else None,
        cashier_name=cashier.full_name if cashier else None,
        closed_by_name=closed_by.full_name if closed_by else None,
        decimals=decimals,
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="rapport-z-{report.number}.pdf"'},
    )


@router.get("/cash/z-reports/{session_id}", summary="Rapport Z figé (JSON)")
async def get_z_report(
    session_id: int,
    ctx: RequestContext = Depends(require_permission("cash:view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        report: CashZReport = await cash_service.get_z_report(session, ctx, session_id)
    except cash_service.CashError as error:
        raise _handle(error) from error
    return cash_service.z_report_payload(report)
