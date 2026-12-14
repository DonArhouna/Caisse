"""Caisse : registres, sessions, mouvements et rapport Z.

Règles structurantes :
- une seule session ouverte par caisse (index unique partiel en base) ;
- toute écriture de session se fait sous `SELECT ... FOR UPDATE` ;
- le journal des mouvements et des encaissements est append-only ;
- le rapport Z est créé dans la même transaction que la fermeture, avec un
  numéro séquentiel sans trou (service de numérotation existant) ;
- tous les montants sont des `Decimal`, arrondis selon la devise de la société.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cash import CashMovement, CashPayment, CashSession, CashZReport
from app.models.organization import CashRegister, Company, PaymentMethod, Site
from app.models.sale import Sale
from app.services import numbering
from app.utils.format import quantize_amount

MAX_PAGE_SIZE = 200
PAYMENT_BUCKETS = {
    "cash": "cash",
    "card": "card",
    "credit_card": "card",
    "mobile_money": "mobile",
    "mobile": "mobile",
    "cheque": "cheque",
    "check": "cheque",
    "credit": "credit",
}


class CashError(ValueError):
    """Règle de caisse violée (session déjà ouverte, montant invalide…)."""


class CashPermissionError(CashError):
    """Session d'un autre caissier sans `cash:view_all`."""


def _company(ctx) -> int:
    if ctx.company_id is None:
        raise CashError("Aucune société active")
    return int(ctx.company_id)


def _money(value: Any, decimals: int) -> Decimal:
    """Arrondit un montant selon la devise (Decimal uniquement)."""
    if value is None:
        return quantize_amount(0, decimals) or Decimal("0")
    rounded = quantize_amount(value, decimals)
    if rounded is None:
        return Decimal("0")
    return rounded


async def currency_decimals(session: AsyncSession, company_id: int) -> int:
    row = (await session.execute(select(Company.currency_code).where(Company.id == company_id))).scalar_one_or_none()
    if row is None:
        return 2
    from app.models.organization import Currency

    decimals = (await session.execute(select(Currency.decimals).where(Currency.code == row))).scalar_one_or_none()
    return int(decimals) if decimals is not None else 2


async def blind_closing_enabled(session: AsyncSession, company_id: int) -> bool:
    value = (
        await session.execute(select(Company.blind_cash_closing).where(Company.id == company_id))
    ).scalar_one_or_none()
    return bool(value)


# ── Registres (caisses) ────────────────────────────────────────────────────


async def _site_scope(session: AsyncSession, ctx, site_id: int) -> Site:
    site = await session.get(Site, site_id)
    if site is None or site.company_id != _company(ctx):
        raise CashError("Site introuvable pour cette société")
    if ctx.site_id is not None and int(ctx.site_id) != site_id:
        raise CashError("Site hors du contexte actif")
    return site


async def create_register(session: AsyncSession, ctx, payload) -> CashRegister:
    await _site_scope(session, ctx, payload.site_id)
    register = CashRegister(**payload.model_dump(), created_by=ctx.user.id)
    try:
        async with session.begin_nested():
            session.add(register)
            await session.flush()
    except IntegrityError as exc:
        raise CashError("Code de caisse déjà utilisé sur ce site") from exc
    return register


async def get_register(session: AsyncSession, ctx, register_id: int) -> CashRegister:
    stmt = (
        select(CashRegister)
        .join(Site, Site.id == CashRegister.site_id)
        .where(
            CashRegister.id == register_id,
            CashRegister.deleted_at.is_(None),
            Site.company_id == _company(ctx),
        )
    )
    if ctx.site_id is not None:
        stmt = stmt.where(CashRegister.site_id == int(ctx.site_id))
    register = (await session.execute(stmt)).scalar_one_or_none()
    if register is None:
        raise CashError("Caisse introuvable")
    return register


async def list_registers(session: AsyncSession, ctx) -> list[CashRegister]:
    stmt = (
        select(CashRegister)
        .join(Site, Site.id == CashRegister.site_id)
        .where(Site.company_id == _company(ctx), CashRegister.deleted_at.is_(None))
        .order_by(CashRegister.code)
    )
    if ctx.site_id is not None:
        stmt = stmt.where(CashRegister.site_id == int(ctx.site_id))
    return list((await session.execute(stmt)).scalars().all())


async def update_register(session: AsyncSession, ctx, register: CashRegister, payload) -> CashRegister:
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(register, key, value)
    register.updated_by = ctx.user.id
    await session.flush()
    return register


async def delete_register(session: AsyncSession, ctx, register: CashRegister) -> None:
    open_session = (
        await session.execute(
            select(CashSession.id).where(
                CashSession.cash_register_id == register.id,
                CashSession.status == "open",
                CashSession.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if open_session is not None:
        raise CashError("Impossible de supprimer une caisse avec une session ouverte")
    register.deleted_at = datetime.now(UTC)
    register.updated_by = ctx.user.id
    await session.flush()


# ── Sessions ───────────────────────────────────────────────────────────────


def _visible(ctx, session: CashSession) -> bool:
    if ctx.has("cash:view_all"):
        return True
    return session.user_id == ctx.user.id


def _scoped(ctx, stmt):
    stmt = stmt.where(CashSession.company_id == _company(ctx))
    if ctx.site_id is not None:
        stmt = stmt.where(CashSession.site_id == int(ctx.site_id))
    if not ctx.has("cash:view_all"):
        stmt = stmt.where(CashSession.user_id == ctx.user.id)
    return stmt


async def open_session(session: AsyncSession, ctx, payload) -> tuple[CashSession, int]:
    register = await get_register(session, ctx, payload.cash_register_id)
    if not register.is_active:
        raise CashError("Caisse inactive")
    decimals = await currency_decimals(session, _company(ctx))
    opening = _money(payload.opening_balance, decimals)
    if opening < 0:
        raise CashError("Le solde d'ouverture doit être positif ou nul")

    cash_session = CashSession(
        code=f"CS-{uuid.uuid4().hex[:10].upper()}",
        cash_register_id=register.id,
        user_id=ctx.user.id,
        company_id=_company(ctx),
        site_id=register.site_id,
        opening_balance_actual=opening,
        opening_balance_expected=opening,
        notes=payload.notes,
        status="open",
        opened_at=datetime.now(UTC),
        created_by=ctx.user.id,
    )
    try:
        async with session.begin_nested():
            session.add(cash_session)
            await session.flush()
    except IntegrityError as exc:
        raise CashError("Une session est déjà ouverte sur cette caisse") from exc
    return cash_session, decimals


async def get_session(session: AsyncSession, ctx, session_id: int) -> tuple[CashSession, int]:
    cash_session = (
        await session.execute(_scoped(ctx, select(CashSession).where(CashSession.id == session_id)))
    ).scalar_one_or_none()
    if cash_session is None:
        raise CashError("Session de caisse introuvable")
    decimals = await currency_decimals(session, cash_session.company_id)
    return cash_session, decimals


async def list_sessions(
    session: AsyncSession,
    ctx,
    *,
    cash_register_id: int | None = None,
    user_id: int | None = None,
    status: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[CashSession], int, int]:
    """Historique filtré et paginé côté serveur. Retourne (lignes, total, décimales)."""
    stmt = select(CashSession)
    stmt = _scoped(ctx, stmt)
    if cash_register_id is not None:
        stmt = stmt.where(CashSession.cash_register_id == cash_register_id)
    if user_id is not None:
        stmt = stmt.where(CashSession.user_id == user_id)
    if status is not None:
        stmt = stmt.where(CashSession.status == status)
    if date_from is not None:
        stmt = stmt.where(CashSession.opened_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(CashSession.opened_at <= date_to)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = list(
        (
            await session.execute(
                stmt.order_by(CashSession.opened_at.desc(), CashSession.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    decimals = await currency_decimals(session, _company(ctx))
    return rows, int(total), decimals


async def _locked_session(session: AsyncSession, ctx, session_id: int) -> CashSession:
    cash_session = (
        await session.execute(
            _scoped(ctx, select(CashSession).where(CashSession.id == session_id))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if cash_session is None:
        raise CashError("Session de caisse introuvable")
    return cash_session


async def add_movement(session: AsyncSession, ctx, session_id: int, payload) -> CashMovement:
    """Écrit un mouvement sous verrou de session, dans la transaction courante."""
    if not ctx.has("cash:view_all") and not ctx.has("cash:movement"):
        raise CashPermissionError("Permission requise : cash:movement")
    cash_session = await _locked_session(session, ctx, session_id)
    if cash_session.status != "open":
        raise CashError("Session fermée : mouvement impossible")
    if cash_session.user_id != ctx.user.id and not ctx.has("cash:view_all"):
        raise CashPermissionError("Session d'un autre caissier")
    decimals = await currency_decimals(session, cash_session.company_id)
    amount = _money(payload.amount, decimals)
    if amount <= 0:
        raise CashError("Le montant doit être strictement positif")
    if not payload.reason.strip():
        raise CashError("Le motif est obligatoire")
    movement = CashMovement(
        session_id=cash_session.id,
        company_id=cash_session.company_id,
        site_id=cash_session.site_id,
        user_id=ctx.user.id,
        movement_type=payload.movement_type,
        amount=amount,
        reason=payload.reason.strip(),
        created_by=ctx.user.id,
    )
    session.add(movement)
    await session.flush()
    return movement


async def list_movements(session: AsyncSession, ctx, session_id: int) -> list[CashMovement]:
    cash_session, _ = await get_session(session, ctx, session_id)
    stmt = (
        select(CashMovement)
        .where(CashMovement.session_id == cash_session.id)
        .order_by(CashMovement.created_at, CashMovement.id)
    )
    return list((await session.execute(stmt)).scalars().all())


async def totals(session: AsyncSession, cash_session: CashSession, decimals: int) -> dict[str, Any]:
    """Totaux calculés depuis le journal des encaissements et des mouvements."""
    payment_rows = (
        await session.execute(
            select(CashPayment.amount, PaymentMethod.type, PaymentMethod.is_cash)
            .join(PaymentMethod, PaymentMethod.id == CashPayment.payment_method_id)
            .where(CashPayment.session_id == cash_session.id, CashPayment.deleted_at.is_(None))
        )
    ).all()

    buckets = {
        "cash": Decimal("0"),
        "card": Decimal("0"),
        "mobile": Decimal("0"),
        "cheque": Decimal("0"),
        "credit": Decimal("0"),
    }
    other: dict[str, Decimal] = {}
    cash_net = Decimal("0")
    refund = Decimal("0")
    for amount, method_type, is_cash in payment_rows:
        value = _money(amount, decimals)
        key = "cash" if is_cash else PAYMENT_BUCKETS.get(str(method_type).lower())
        if key is None:
            other[str(method_type)] = other.get(str(method_type), Decimal("0")) + value
        else:
            buckets[key] += value
        if is_cash:
            cash_net += value
            if value < 0:
                refund += -value

    movements = (
        await session.execute(
            select(CashMovement.movement_type, func.coalesce(func.sum(CashMovement.amount), 0))
            .where(CashMovement.session_id == cash_session.id, CashMovement.deleted_at.is_(None))
            .group_by(CashMovement.movement_type)
        )
    ).all()
    movement_totals = {movement_type: _money(amount, decimals) for movement_type, amount in movements}
    total_in = movement_totals.get("in", Decimal("0"))
    total_out = movement_totals.get("out", Decimal("0"))

    opening = _money(cash_session.opening_balance_actual, decimals)
    theoretical = _money(opening + cash_net + total_in - total_out, decimals)

    breakdown = {
        "cash": str(buckets["cash"]),
        "card": str(buckets["card"]),
        "mobile_money": str(buckets["mobile"]),
        "cheque": str(buckets["cheque"]),
        "credit": str(buckets["credit"]),
    }
    breakdown.update({f"other:{key}": str(value) for key, value in other.items()})

    return {
        "opening_balance": opening,
        "theoretical_cash": theoretical,
        "payments_cash": buckets["cash"],
        "payments_card": buckets["card"],
        "payments_mobile": buckets["mobile"],
        "payments_cheque": buckets["cheque"],
        "payments_credit": buckets["credit"],
        "total_in": total_in,
        "total_out": total_out,
        "total_refund": refund,
        "breakdown": breakdown,
    }


def parse_sequence(number: str) -> int:
    try:
        return int(number.rsplit("-", 1)[-1])
    except (TypeError, ValueError):
        return 0


async def close_session(session: AsyncSession, ctx, session_id: int, payload) -> tuple[CashSession, CashZReport, int]:
    """Ferme la session, crée le rapport Z et fige les totaux dans la même transaction."""
    cash_session = await _locked_session(session, ctx, session_id)
    if cash_session.status == "closed":
        raise CashError("Session déjà fermée")
    if cash_session.user_id != ctx.user.id and not ctx.has("cash:view_all"):
        raise CashPermissionError("Session d'un autre caissier")

    company_id = cash_session.company_id
    decimals = await currency_decimals(session, company_id)
    values = await totals(session, cash_session, decimals)
    counted = _money(payload.counted_balance, decimals)
    difference = _money(counted - values["theoretical_cash"], decimals)
    comment = (payload.comment or "").strip() or None
    if difference != 0 and not comment:
        raise CashError("Un commentaire est obligatoire si l'écart n'est pas nul")

    number = await numbering.next_document_code(
        session,
        company_id=company_id,
        site_id=cash_session.site_id,
        kind="zreport",
        prefix="Z",
    )
    closed_at = datetime.now(UTC)

    report = CashZReport(
        session_id=cash_session.id,
        company_id=company_id,
        site_id=cash_session.site_id,
        cash_register_id=cash_session.cash_register_id,
        cashier_id=cash_session.user_id,
        closed_by_id=ctx.user.id,
        number=number,
        sequence=parse_sequence(number),
        opened_at=cash_session.opened_at,
        closed_at=closed_at,
        opening_balance=values["opening_balance"],
        theoretical_cash=values["theoretical_cash"],
        counted_cash=counted,
        difference=difference,
        payments_cash=values["payments_cash"],
        payments_card=values["payments_card"],
        payments_mobile=values["payments_mobile"],
        payments_cheque=values["payments_cheque"],
        payments_credit=values["payments_credit"],
        total_in=values["total_in"],
        total_out=values["total_out"],
        total_refund=values["total_refund"],
        comment=comment,
        breakdown_json=str(values["breakdown"]),
        created_by=ctx.user.id,
    )
    session.add(report)
    await session.flush()

    cash_session.status = "closed"
    cash_session.closing_balance_expected = values["theoretical_cash"]
    cash_session.closing_balance_actual = counted
    cash_session.cash_difference = difference
    cash_session.closing_comment = comment
    cash_session.closed_at = closed_at
    cash_session.closed_by_id = ctx.user.id
    cash_session.updated_by = ctx.user.id
    await session.flush()
    return cash_session, report, decimals


async def get_z_report(session: AsyncSession, ctx, session_id: int) -> CashZReport:
    cash_session, _ = await get_session(session, ctx, session_id)
    report = (
        await session.execute(select(CashZReport).where(CashZReport.session_id == cash_session.id))
    ).scalar_one_or_none()
    if report is None:
        raise CashError("Rapport Z introuvable")
    return report


async def open_sale_count(session: AsyncSession, session_id: int) -> int:
    return int(
        (
            await session.execute(select(func.count()).select_from(Sale).where(Sale.cash_session_id == session_id))
        ).scalar_one()
    )


def session_payload(cash_session: CashSession, decimals: int, *, hide_theoretical: bool) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": cash_session.id,
        "code": cash_session.code,
        "cash_register_id": cash_session.cash_register_id,
        "user_id": cash_session.user_id,
        "company_id": cash_session.company_id,
        "site_id": cash_session.site_id,
        "status": cash_session.status,
        "opening_balance": str(cash_session.opening_balance_actual),
        "counted_cash": _optional_str(cash_session.closing_balance_actual),
        "difference": None if hide_theoretical else _optional_str(cash_session.cash_difference),
        "comment": cash_session.closing_comment,
        "opened_at": cash_session.opened_at,
        "closed_at": cash_session.closed_at,
        "closed_by_id": cash_session.closed_by_id,
        "currency_decimals": decimals,
    }
    data["theoretical_cash"] = None if hide_theoretical else _optional_str(cash_session.closing_balance_expected)
    return data


def _optional_str(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def z_report_payload(report: CashZReport) -> dict[str, Any]:
    return {
        "id": report.id,
        "session_id": report.session_id,
        "number": report.number,
        "sequence": report.sequence,
        "company_id": report.company_id,
        "site_id": report.site_id,
        "cash_register_id": report.cash_register_id,
        "cashier_id": report.cashier_id,
        "closed_by_id": report.closed_by_id,
        "opened_at": report.opened_at,
        "closed_at": report.closed_at,
        "opening_balance": str(report.opening_balance),
        "theoretical_cash": str(report.theoretical_cash),
        "counted_cash": str(report.counted_cash),
        "difference": str(report.difference),
        "payments_cash": str(report.payments_cash),
        "payments_card": str(report.payments_card),
        "payments_mobile": str(report.payments_mobile),
        "payments_cheque": str(report.payments_cheque),
        "payments_credit": str(report.payments_credit),
        "total_in": str(report.total_in),
        "total_out": str(report.total_out),
        "total_refund": str(report.total_refund),
        "comment": report.comment,
    }
