"""Caisse : registres, sessions, mouvements, clôture, rapport Z et PDF.

Couvre les points 2 à 9 de la phase 6 : concurrence d'ouverture, mouvements
append-only, fermeture sous verrou avec totaux Decimal, clôture à l'aveugle,
rapport Z séquentiel et figé, permissions et isolation société/site.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.deps import RequestContext
from app.models.cash import CashPayment, CashSession, CashZReport
from app.models.numbering import NumberingSeries
from app.models.organization import CashRegister, PaymentMethod
from app.services import cash as cash_service
from app.services import numbering
from app.services.numbering import NumberingError
from tests.factories import headers, login_token, make_company, make_role, make_site, make_user

CASHIER_PERMS = ["cash:view", "cash:open", "cash:close", "cash:movement"]
VIEW_ALL_PERMS = [*CASHIER_PERMS, "cash:view_all", "cash:export", "settings:update"]


async def _setup(session: AsyncSession, code: str, *, decimals: int = 2, currency: str = "EUR"):
    """Société, site, caisse, moyens de paiement, caissier et deux utilisateurs."""
    company = await make_company(session, code, currency=currency, decimals=decimals)
    site = await make_site(session, company)
    role = await make_role(session, f"{code.lower()}_cash", CASHIER_PERMS, company.id)
    manager_role = await make_role(session, f"{code.lower()}_mgr", VIEW_ALL_PERMS, company.id)
    cashier = await make_user(session, f"{code.lower()}@exemple.com", role=role, company=company, site=site)
    manager = await make_user(session, f"{code.lower()}-mgr@exemple.com", role=manager_role, company=company, site=site)
    other = await make_user(session, f"{code.lower()}-other@exemple.com", role=role, company=company, site=site)
    register = CashRegister(code=f"C{code[-4:]}", site_id=site.id, name="Caisse test")
    session.add(register)
    methods: dict[str, PaymentMethod] = {}
    for method_code, method_type, is_cash in (
        ("CASH", "cash", True),
        ("CARD", "card", False),
        ("MOBILE", "mobile_money", False),
        ("CHEQUE", "cheque", False),
        ("CREDIT", "credit", False),
    ):
        method = PaymentMethod(
            code=method_code,
            name=method_code,
            company_id=company.id,
            type=method_type,
            is_cash=is_cash,
        )
        session.add(method)
        methods[method_code] = method
    await session.flush()
    return SimpleNamespace(
        company=company,
        site=site,
        role=role,
        manager_role=manager_role,
        cashier=cashier,
        manager=manager,
        other=other,
        register=register,
        methods=methods,
    )


def _ctx(setup, user, permissions=CASHIER_PERMS) -> RequestContext:
    return RequestContext(
        user=user,
        company_id=setup.company.id,
        site_id=setup.site.id,
        permissions=frozenset(permissions),
    )


async def _open(session, setup, *, opening: str = "0", user=None) -> CashSession:
    cash_session, _ = await cash_service.open_session(
        session,
        _ctx(setup, user or setup.cashier),
        SimpleNamespace(cash_register_id=setup.register.id, opening_balance=Decimal(opening), notes=None),
    )
    return cash_session


def _close_payload(counted: str, comment: str | None = None):
    return SimpleNamespace(counted_balance=Decimal(counted), comment=comment)


async def _pay(session, setup, cash_session, method: str, amount: str):
    session.add(
        CashPayment(
            session_id=cash_session.id,
            payment_method_id=setup.methods[method].id,
            payment_method=method,
            amount=Decimal(amount),
        )
    )
    await session.flush()


async def _move(session, setup, cash_session, movement_type: str, amount: str, reason: str = "motif"):
    return await cash_service.add_movement(
        session,
        _ctx(setup, setup.cashier),
        cash_session.id,
        SimpleNamespace(movement_type=movement_type, amount=Decimal(amount), reason=reason),
    )


async def _auth(api_client, email: str) -> dict[str, str]:
    return headers(await login_token(api_client, email))


# ── Point 1 : registres ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_register_crud_and_partial_unique_code(api_client, db_session):
    setup = await _setup(db_session, "REG-CRUD")
    await db_session.commit()
    manager_auth = await _auth(api_client, "reg-crud-mgr@exemple.com")
    cashier_auth = await _auth(api_client, "reg-crud@exemple.com")

    forbidden = await api_client.post(
        "/api/v1/cash/registers",
        headers=cashier_auth,
        json={"code": "C9", "site_id": setup.site.id, "name": "Caisse 9"},
    )
    assert forbidden.status_code == 403

    created = await api_client.post(
        "/api/v1/cash/registers",
        headers=manager_auth,
        json={"code": "C9", "site_id": setup.site.id, "name": "Caisse 9"},
    )
    assert created.status_code == 201, created.text
    register_id = created.json()["id"]

    duplicate = await api_client.post(
        "/api/v1/cash/registers",
        headers=manager_auth,
        json={"code": "C9", "site_id": setup.site.id, "name": "Doublon"},
    )
    assert duplicate.status_code == 409

    listed = await api_client.get("/api/v1/cash/registers", headers=manager_auth)
    assert listed.status_code == 200
    assert {item["code"] for item in listed.json()["items"]} >= {"C9"}

    patched = await api_client.patch(
        f"/api/v1/cash/registers/{register_id}", headers=manager_auth, json={"name": "Caisse 9 bis"}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Caisse 9 bis"

    deleted = await api_client.delete(f"/api/v1/cash/registers/{register_id}", headers=manager_auth)
    assert deleted.status_code == 204

    # Le code est libéré par le soft delete (unicité partielle WHERE deleted_at IS NULL).
    recreated = await api_client.post(
        "/api/v1/cash/registers",
        headers=manager_auth,
        json={"code": "C9", "site_id": setup.site.id, "name": "Caisse 9 encore"},
    )
    assert recreated.status_code == 201, recreated.text


# ── Point 2 : une seule session ouverte (index unique + concurrence) ───────


@pytest.mark.asyncio
async def test_concurrent_open_on_same_register_allows_one(test_database_url):
    """Deux ouvertures simultanées sur des connexions distinctes : une seule réussit."""
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    code = f"CX-{uuid.uuid4().hex[:6].upper()}"
    try:
        async with maker() as setup_session:
            setup = await _setup(setup_session, code, currency="XOF", decimals=0)
            await setup_session.commit()
            register_id = setup.register.id
            company_id, site_id, user_id = setup.company.id, setup.site.id, setup.cashier.id

        ctx = RequestContext(
            user=SimpleNamespace(id=user_id, is_superuser=False),
            company_id=company_id,
            site_id=site_id,
            permissions=frozenset(CASHIER_PERMS),
        )
        payload = SimpleNamespace(cash_register_id=register_id, opening_balance=Decimal("0"), notes=None)
        locked = asyncio.Event()
        release = asyncio.Event()
        results: list[str] = []

        async def attempt(*, hold: bool) -> None:
            async with maker() as session:
                try:
                    await cash_service.open_session(session, ctx, payload)
                except cash_service.CashError:
                    await session.rollback()
                    results.append("refused")
                    return
                if hold:
                    locked.set()
                    await release.wait()
                await session.commit()
                results.append("accepted")

        first = asyncio.create_task(attempt(hold=True))
        await asyncio.wait_for(locked.wait(), timeout=10)
        second = asyncio.create_task(attempt(hold=False))
        await asyncio.sleep(0.3)
        release.set()
        await asyncio.gather(first, second)

        assert sorted(results) == ["accepted", "refused"]
        async with maker() as check:
            count = (
                await check.execute(
                    select(func.count())
                    .select_from(CashSession)
                    .where(CashSession.cash_register_id == register_id, CashSession.status == "open")
                )
            ).scalar_one()
            assert count == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_open_second_session_returns_conflict(api_client, db_session):
    setup = await _setup(db_session, "OPEN-409")
    await db_session.commit()
    cashier = await _auth(api_client, "open-409@exemple.com")
    payload = {"cash_register_id": setup.register.id, "opening_balance": "10.00"}
    first = await api_client.post("/api/v1/cash/sessions", headers=cashier, json=payload)
    assert first.status_code == 201, first.text
    assert first.json()["status"] == "open"
    second = await api_client.post("/api/v1/cash/sessions", headers=cashier, json=payload)
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_open_session_requires_permission(api_client, db_session):
    setup = await _setup(db_session, "OPEN-403")
    role = await make_role(db_session, "open_no_perm", ["cash:view"], setup.company.id)
    user = await make_user(db_session, "viewer-403@exemple.com", role=role, company=setup.company, site=setup.site)
    await db_session.commit()
    auth = await _auth(api_client, user.email)
    response = await api_client.post(
        "/api/v1/cash/sessions", headers=auth, json={"cash_register_id": setup.register.id, "opening_balance": "0"}
    )
    assert response.status_code == 403


# ── Point 3 : mouvements de caisse ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_movement_requires_reason_and_positive_amount(api_client, db_session):
    setup = await _setup(db_session, "MOV-VALID")
    await db_session.commit()
    cashier = await _auth(api_client, "mov-valid@exemple.com")
    opened = await api_client.post(
        "/api/v1/cash/sessions", headers=cashier, json={"cash_register_id": setup.register.id}
    )
    session_id = opened.json()["id"]

    missing_reason = await api_client.post(
        f"/api/v1/cash/sessions/{session_id}/movements",
        headers=cashier,
        json={"movement_type": "in", "amount": "5.00"},
    )
    assert missing_reason.status_code == 422
    zero = await api_client.post(
        f"/api/v1/cash/sessions/{session_id}/movements",
        headers=cashier,
        json={"movement_type": "out", "amount": "0", "reason": "test"},
    )
    assert zero.status_code == 422
    created = await api_client.post(
        f"/api/v1/cash/sessions/{session_id}/movements",
        headers=cashier,
        json={"movement_type": "in", "amount": "5.00", "reason": "Apport"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["movement_type"] == "in"


@pytest.mark.asyncio
async def test_movement_on_closed_session_refused(api_client, db_session):
    setup = await _setup(db_session, "MOV-CLOSED")
    await db_session.commit()
    cashier = await _auth(api_client, "mov-closed@exemple.com")
    opened = (
        await api_client.post("/api/v1/cash/sessions", headers=cashier, json={"cash_register_id": setup.register.id})
    ).json()
    closed = await api_client.post(
        f"/api/v1/cash/sessions/{opened['id']}/close",
        headers=cashier,
        json={"counted_balance": "0.00"},
    )
    assert closed.status_code == 200, closed.text
    refused = await api_client.post(
        f"/api/v1/cash/sessions/{opened['id']}/movements",
        headers=cashier,
        json={"movement_type": "in", "amount": "1.00", "reason": "Après fermeture"},
    )
    assert refused.status_code == 409


@pytest.mark.asyncio
async def test_movement_journal_is_append_only(db_session):
    setup = await _setup(db_session, "MOV-ONLY")
    cash_session = await _open(db_session, setup)
    movement = await _move(db_session, setup, cash_session, "out", "12.50", "Dépense")
    await db_session.flush()
    with pytest.raises(DBAPIError):
        await db_session.execute(text("UPDATE cash_movements SET amount = 99 WHERE id = :id"), {"id": movement.id})


# ── Points 4, 6, 7 : fermeture, Decimal, ventilation et rapport Z ──────────


@pytest.mark.asyncio
async def test_close_computes_decimal_totals_and_creates_z_report(api_client, db_session):
    setup = await _setup(db_session, "CLOSE-CALC", decimals=2)
    cash_session = await _open(db_session, setup, opening="100.00")
    await _pay(db_session, setup, cash_session, "CASH", "500.00")
    await _pay(db_session, setup, cash_session, "CASH", "-25.00")  # remboursement espèces
    await _pay(db_session, setup, cash_session, "CARD", "200.50")
    await _pay(db_session, setup, cash_session, "MOBILE", "50.25")
    await _pay(db_session, setup, cash_session, "CHEQUE", "30.00")
    await _pay(db_session, setup, cash_session, "CREDIT", "20.00")
    await _move(db_session, setup, cash_session, "in", "10.00", "Apport")
    await _move(db_session, setup, cash_session, "out", "5.00", "Retrait")
    await db_session.commit()

    cashier = await _auth(api_client, "close-calc@exemple.com")
    response = await api_client.post(
        f"/api/v1/cash/sessions/{cash_session.id}/close",
        headers=cashier,
        json={"counted_balance": "580.00"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    report = body["z_report"]
    assert Decimal(report["theoretical_cash"]) == Decimal("580.00")
    assert Decimal(report["difference"]) == Decimal("0")
    assert Decimal(report["payments_cash"]) == Decimal("475.00")
    assert Decimal(report["payments_card"]) == Decimal("200.50")
    assert Decimal(report["payments_mobile"]) == Decimal("50.25")
    assert Decimal(report["payments_cheque"]) == Decimal("30.00")
    assert Decimal(report["payments_credit"]) == Decimal("20.00")
    assert Decimal(report["total_in"]) == Decimal("10.00")
    assert Decimal(report["total_out"]) == Decimal("5.00")
    assert Decimal(report["total_refund"]) == Decimal("25.00")
    assert report["number"] == "Z-00001"
    assert body["session"]["status"] == "closed"

    # Un seul rapport Z par session, et il est figé.
    second = await api_client.post(
        f"/api/v1/cash/sessions/{cash_session.id}/close",
        headers=cashier,
        json={"counted_balance": "580.00"},
    )
    assert second.status_code == 409

    stored = (
        await db_session.execute(select(CashZReport).where(CashZReport.session_id == cash_session.id))
    ).scalar_one()
    with pytest.raises(DBAPIError):
        await db_session.execute(text("UPDATE cash_z_reports SET counted_cash = 1 WHERE id = :id"), {"id": stored.id})


@pytest.mark.asyncio
async def test_close_difference_signs_and_mandatory_comment(api_client, db_session):
    setup = await _setup(db_session, "CLOSE-DIFF")
    await db_session.commit()
    cashier = await _auth(api_client, "close-diff@exemple.com")

    async def open_and_close(counted: str, comment: str | None):
        opened = await api_client.post(
            "/api/v1/cash/sessions",
            headers=cashier,
            json={"cash_register_id": setup.register.id, "opening_balance": "100.00"},
        )
        session_id = opened.json()["id"]
        return await api_client.post(
            f"/api/v1/cash/sessions/{session_id}/close",
            headers=cashier,
            json={"counted_balance": counted, "comment": comment},
        )

    missing_comment = await open_and_close("110.00", None)
    assert missing_comment.status_code == 409
    # La session reste ouverte : on la ferme avec le commentaire obligatoire.
    still_open = await api_client.get("/api/v1/cash/sessions?status=open", headers=cashier)
    session_id = still_open.json()["items"][0]["id"]
    retried = await api_client.post(
        f"/api/v1/cash/sessions/{session_id}/close",
        headers=cashier,
        json={"counted_balance": "110.00", "comment": "Écart expliqué"},
    )
    assert retried.status_code == 200, retried.text

    positive = await open_and_close("110.00", "Excédent constaté")
    assert positive.status_code == 200, positive.text
    assert Decimal(positive.json()["z_report"]["difference"]) == Decimal("10.00")

    negative = await open_and_close("90.00", "Manquant")
    assert negative.status_code == 200, negative.text
    assert Decimal(negative.json()["z_report"]["difference"]) == Decimal("-10.00")

    zero = await open_and_close("100.00", None)
    assert zero.status_code == 200, zero.text
    assert Decimal(zero.json()["z_report"]["difference"]) == Decimal("0")


@pytest.mark.asyncio
async def test_closed_session_is_immutable_in_database(db_session):
    setup = await _setup(db_session, "CLOSE-LOCK")
    cash_session = await _open(db_session, setup)
    cash_session.status = "closed"
    cash_session.closed_at = datetime.now(UTC)
    await db_session.flush()
    with pytest.raises(DBAPIError):
        await db_session.execute(
            text("UPDATE cash_sessions SET notes = 'réouverture' WHERE id = :id"), {"id": cash_session.id}
        )


@pytest.mark.asyncio
async def test_z_report_append_only_and_single_per_session(db_session):
    setup = await _setup(db_session, "Z-ONLY")
    cash_session = await _open(db_session, setup)
    report = CashZReport(
        session_id=cash_session.id,
        company_id=setup.company.id,
        site_id=setup.site.id,
        cash_register_id=setup.register.id,
        cashier_id=setup.cashier.id,
        closed_by_id=setup.cashier.id,
        number="Z-00001",
        sequence=1,
        opened_at=datetime.now(UTC),
        closed_at=datetime.now(UTC),
        opening_balance=Decimal("0"),
        theoretical_cash=Decimal("0"),
        counted_cash=Decimal("0"),
        difference=Decimal("0"),
    )
    db_session.add(report)
    await db_session.flush()

    db_session.add(
        CashZReport(
            session_id=cash_session.id,
            company_id=setup.company.id,
            site_id=setup.site.id,
            cash_register_id=setup.register.id,
            cashier_id=setup.cashier.id,
            closed_by_id=setup.cashier.id,
            number="Z-00002",
            sequence=2,
            opened_at=datetime.now(UTC),
            closed_at=datetime.now(UTC),
            opening_balance=Decimal("0"),
            theoretical_cash=Decimal("0"),
            counted_cash=Decimal("0"),
            difference=Decimal("0"),
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_z_report_grants_refuse_update_and_delete_as_app_role(db_session):
    rows = (
        await db_session.execute(
            text(
                """
                SELECT has_table_privilege('casse_app', 'cash_z_reports', 'UPDATE'),
                       has_table_privilege('casse_app', 'cash_z_reports', 'DELETE'),
                       has_table_privilege('casse_app', 'cash_movements', 'UPDATE'),
                       has_table_privilege('casse_app', 'cash_payments', 'DELETE'),
                       has_table_privilege('casse_app', 'cash_sessions', 'UPDATE')
                """
            )
        )
    ).one()
    assert rows == (False, False, False, False, True)


@pytest.mark.asyncio
async def test_z_report_sequential_and_pdf_export(api_client, db_session):
    setup = await _setup(db_session, "Z-SEQ")
    await db_session.commit()
    cashier = await _auth(api_client, "z-seq@exemple.com")
    numbers: list[str] = []
    for _ in range(2):
        opened = await api_client.post(
            "/api/v1/cash/sessions", headers=cashier, json={"cash_register_id": setup.register.id}
        )
        closed = await api_client.post(
            f"/api/v1/cash/sessions/{opened.json()['id']}/close",
            headers=cashier,
            json={"counted_balance": "0.00"},
        )
        assert closed.status_code == 200, closed.text
        numbers.append(closed.json()["z_report"]["number"])
    assert numbers == ["Z-00001", "Z-00002"]

    manager = await _auth(api_client, "z-seq-mgr@exemple.com")
    pdf = await api_client.get(f"/api/v1/cash/z-reports/pdf/{opened.json()['id']}", headers=manager)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")

    denied = await api_client.get(
        f"/api/v1/cash/z-reports/pdf/{opened.json()['id']}",
        headers=headers(await login_token(api_client, "z-seq-other@exemple.com")),
    )
    assert denied.status_code == 403


@pytest.mark.asyncio
async def test_close_rolls_back_everything_when_numbering_fails(test_database_url, monkeypatch):
    """Échec en cours de fermeture : session ouverte, aucun Z, numéro non consommé."""
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    code = f"RB-{uuid.uuid4().hex[:6].upper()}"
    try:
        async with maker() as setup_session:
            setup = await _setup(setup_session, code, currency="XOF", decimals=0)
            cash_session = await _open(setup_session, setup)
            await setup_session.commit()
            session_id = cash_session.id
            company_id, site_id = setup.company.id, setup.site.id

        async def boom(*args, **kwargs):
            raise NumberingError("panne simulée")

        monkeypatch.setattr(numbering, "next_document_code", boom)
        ctx = RequestContext(
            user=SimpleNamespace(id=setup.cashier.id, is_superuser=False),
            company_id=company_id,
            site_id=site_id,
            permissions=frozenset(CASHIER_PERMS),
        )
        async with maker() as session:
            with pytest.raises(NumberingError):
                await cash_service.close_session(
                    session, ctx, session_id, SimpleNamespace(counted_balance=Decimal("0"), comment=None)
                )
            await session.rollback()

        async with maker() as check:
            stored = await check.get(CashSession, session_id)
            assert stored.status == "open"
            reports = (
                await check.execute(
                    select(func.count()).select_from(CashZReport).where(CashZReport.session_id == session_id)
                )
            ).scalar_one()
            assert reports == 0
            series = (
                await check.execute(
                    select(NumberingSeries.current_value).where(
                        NumberingSeries.company_id == company_id, NumberingSeries.code == f"zreport:{site_id}"
                    )
                )
            ).scalar_one_or_none()
            assert series in (None, 1)
    finally:
        await engine.dispose()


# ── Point 5 : clôture à l'aveugle ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_blind_closing_hides_theoretical_from_cashier(api_client, db_session):
    setup = await _setup(db_session, "BLIND")
    setup.company.blind_cash_closing = True
    await db_session.commit()
    cashier = await _auth(api_client, "blind@exemple.com")
    manager = await _auth(api_client, "blind-mgr@exemple.com")
    opened = await api_client.post(
        "/api/v1/cash/sessions",
        headers=cashier,
        json={"cash_register_id": setup.register.id, "opening_balance": "100.00"},
    )
    session_id = opened.json()["id"]

    hidden = await api_client.get(f"/api/v1/cash/sessions/{session_id}", headers=cashier)
    assert hidden.status_code == 200
    assert hidden.json()["theoretical_cash"] is None
    assert hidden.json()["difference"] is None
    listed = await api_client.get("/api/v1/cash/sessions", headers=cashier)
    assert listed.json()["items"][0]["theoretical_cash"] is None

    visible = await api_client.get(f"/api/v1/cash/sessions/{session_id}", headers=manager)
    assert visible.status_code == 200
    assert Decimal(visible.json()["theoretical_cash"]) == Decimal("100.00")


# ── Points 8 et 9 : permissions, isolation, historique ─────────────────────


@pytest.mark.asyncio
async def test_cashier_sees_only_own_sessions(api_client, db_session):
    setup = await _setup(db_session, "OWN")
    await db_session.commit()
    cashier = await _auth(api_client, "own@exemple.com")
    other = await _auth(api_client, "own-other@exemple.com")
    opened = await api_client.post(
        "/api/v1/cash/sessions", headers=cashier, json={"cash_register_id": setup.register.id}
    )
    session_id = opened.json()["id"]

    denied = await api_client.get(f"/api/v1/cash/sessions/{session_id}", headers=other)
    assert denied.status_code == 404
    listed = await api_client.get("/api/v1/cash/sessions", headers=other)
    assert listed.json()["total"] == 0

    manager = await _auth(api_client, "own-mgr@exemple.com")
    managed = await api_client.get("/api/v1/cash/sessions", headers=manager)
    assert managed.status_code == 200
    assert managed.json()["total"] >= 1


@pytest.mark.asyncio
async def test_session_isolation_between_companies(api_client, db_session):
    first = await _setup(db_session, "ISO-A")
    await _setup(db_session, "ISO-B")
    await db_session.commit()
    auth_a = await _auth(api_client, "iso-a@exemple.com")
    auth_b = await _auth(api_client, "iso-b@exemple.com")
    opened = await api_client.post(
        "/api/v1/cash/sessions", headers=auth_a, json={"cash_register_id": first.register.id}
    )
    cross = await api_client.get(f"/api/v1/cash/sessions/{opened.json()['id']}", headers=auth_b)
    assert cross.status_code == 404
    cross_register = await api_client.get(f"/api/v1/cash/registers/{first.register.id}", headers=auth_b)
    assert cross_register.status_code == 404


@pytest.mark.asyncio
async def test_session_history_filters_and_pagination(api_client, db_session):
    setup = await _setup(db_session, "HIST")
    await db_session.commit()
    cashier = await _auth(api_client, "hist@exemple.com")
    for _ in range(3):
        opened = await api_client.post(
            "/api/v1/cash/sessions", headers=cashier, json={"cash_register_id": setup.register.id}
        )
        await api_client.post(
            f"/api/v1/cash/sessions/{opened.json()['id']}/close",
            headers=cashier,
            json={"counted_balance": "0.00"},
        )
    page = await api_client.get("/api/v1/cash/sessions?status=closed&page=1&page_size=2", headers=cashier)
    assert page.status_code == 200
    body = page.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2
    assert body["pages"] == 2
    assert all(item["status"] == "closed" for item in body["items"])

    filtered = await api_client.get(
        f"/api/v1/cash/sessions?cash_register_id={setup.register.id}&user_id={setup.cashier.id}",
        headers=cashier,
    )
    assert filtered.json()["total"] == 3

    since = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    dated = await api_client.get(f"/api/v1/cash/sessions?date_from={since}", headers=cashier)
    assert dated.status_code == 200
    assert dated.json()["total"] == 3


@pytest.mark.asyncio
async def test_movement_requires_cash_movement_permission(api_client, db_session):
    setup = await _setup(db_session, "MOV-403")
    role = await make_role(db_session, "mov_no_perm", ["cash:view", "cash:open"], setup.company.id)
    user = await make_user(db_session, "mov-403-viewer@exemple.com", role=role, company=setup.company, site=setup.site)
    await db_session.commit()
    auth = await _auth(api_client, user.email)
    opened = await api_client.post("/api/v1/cash/sessions", headers=auth, json={"cash_register_id": setup.register.id})
    response = await api_client.post(
        f"/api/v1/cash/sessions/{opened.json()['id']}/movements",
        headers=auth,
        json={"movement_type": "in", "amount": "1.00", "reason": "test"},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_audit_records_open_movement_and_close(api_client, db_session):
    from app.models.audit import AuditEntry

    setup = await _setup(db_session, "AUDIT")
    await db_session.commit()
    cashier = await _auth(api_client, "audit@exemple.com")
    opened = await api_client.post(
        "/api/v1/cash/sessions", headers=cashier, json={"cash_register_id": setup.register.id}
    )
    await api_client.post(
        f"/api/v1/cash/sessions/{opened.json()['id']}/movements",
        headers=cashier,
        json={"movement_type": "in", "amount": "3.00", "reason": "Apport"},
    )
    await api_client.post(
        f"/api/v1/cash/sessions/{opened.json()['id']}/close",
        headers=cashier,
        json={"counted_balance": "3.00"},
    )
    actions = set(
        (
            await db_session.execute(
                select(AuditEntry.action).where(
                    AuditEntry.action.in_(["cash.session_opened", "cash.movement_created", "cash.session_closed"])
                )
            )
        )
        .scalars()
        .all()
    )
    assert {"cash.session_opened", "cash.movement_created", "cash.session_closed"} <= actions
