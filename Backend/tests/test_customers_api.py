"""Clients via HTTP : CRUD, PATCH partiel, isolation, permissions, soldes masqués,
plafond de crédit, client de passage, paiements partiels, relevé et balance âgée.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.models.audit import AuditEntry
from app.models.customer import Customer, CustomerCreditNote
from app.models.organization import Company, Site
from app.models.sale import Invoice, InvoicePayment
from app.models.taxes import TaxCode
from app.services import customers as customers_service
from app.services.customers import CustomerError
from tests.factories import headers, login_token, make_company, make_role, make_site, make_user

CUSTOMER_PERMS = [
    "customers:view",
    "customers:create",
    "customers:update",
    "customers:delete",
    "customers:export",
    "customers:view_balances",
]


async def _company(session, code: str, perms: list[str] | None = None):
    company = await make_company(session, code)
    site = await make_site(session, company)
    role = await make_role(session, f"{code.lower()}_role", perms or CUSTOMER_PERMS, company.id)
    user = await make_user(session, f"{code.lower()}@exemple.com", role=role, company=company, site=site)
    return company, site, user


async def _auth(api_client, email: str) -> dict[str, str]:
    return headers(await login_token(api_client, email))


def _make_invoice(company, site, customer, *, code="FA-001", total="1000", due_days=-10) -> Invoice:
    issue = datetime.now(UTC) - timedelta(days=30)
    return Invoice(
        code=code,
        customer_id=customer.id,
        company_id=company.id,
        site_id=site.id,
        status="issued",
        issue_date=issue,
        due_date=datetime.now(UTC) + timedelta(days=due_days),
        subtotal=Decimal(total),
        total_amount=Decimal(total),
        remaining_amount=Decimal(total),
        paid_amount=Decimal("0"),
    )


@pytest.mark.asyncio
async def test_create_read_list_and_partial_patch(api_client, db_session):
    company, _, _ = await _company(db_session, "CLI-CRUD")
    tax = TaxCode(company_id=company.id, code="TVA18", name="TVA 18 %", rate=Decimal("0.18"))
    db_session.add(tax)
    await db_session.flush()
    auth = await _auth(api_client, "cli-crud@exemple.com")

    created = await api_client.post(
        "/api/v1/customers",
        headers=auth,
        json={
            "code": "cli-001",
            "name": "Entreprise Exemple",
            "type": "company",
            "contact_name": "Alice",
            "email": "contact@exemple.com",
            "phone": "0102030405",
            "fiscal_id": "NIF-123",
            "rccm": "RCCM-456",
            "tax_code_id": str(tax.id),
            "payment_terms": "30 jours fin de mois",
            "payment_terms_days": 30,
            "credit_limit": "500000",
            "external_id": "SAGE-001",
            "is_active": True,
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["code"] == "CLI-001"
    assert body["fiscal_id"] == "NIF-123"
    assert body["rccm"] == "RCCM-456"
    assert body["tax_code_id"] == str(tax.id)
    assert body["balance"] == "0"

    detail = await api_client.get(f"/api/v1/customers/{body['id']}", headers=auth)
    assert detail.status_code == 200, detail.text
    assert detail.json()["external_id"] == "SAGE-001"

    patched = await api_client.patch(f"/api/v1/customers/{body['id']}", headers=auth, json={"name": "Nouveau nom"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Nouveau nom"
    assert patched.json()["code"] == "CLI-001"

    listing = await api_client.get("/api/v1/customers?search=exemple&sort=code&order=desc", headers=auth)
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["code"] == "CLI-001"


@pytest.mark.asyncio
async def test_duplicate_code_and_foreign_tax_code_are_rejected(api_client, db_session):
    company, _, _ = await _company(db_session, "CLI-DUP")
    other = await make_company(db_session, "CLI-DUP-OTHER")
    foreign_tax = TaxCode(company_id=other.id, code="TVA-FR", name="Taxe autre société", rate=Decimal("0.1"))
    db_session.add(foreign_tax)
    await db_session.flush()
    auth = await _auth(api_client, "cli-dup@exemple.com")

    first = await api_client.post("/api/v1/customers", headers=auth, json={"code": "CLI-DUP", "name": "Premier"})
    assert first.status_code == 201, first.text
    duplicate = await api_client.post("/api/v1/customers", headers=auth, json={"code": "cli-dup", "name": "Doublon"})
    assert duplicate.status_code == 400, duplicate.text

    foreign = await api_client.post(
        "/api/v1/customers",
        headers=auth,
        json={"code": "CLI-TAX", "name": "Taxe étrangère", "tax_code_id": str(foreign_tax.id)},
    )
    assert foreign.status_code == 400, foreign.text
    assert company.id != other.id


@pytest.mark.asyncio
async def test_customers_are_isolated_between_companies(api_client, db_session):
    company_a, _, _ = await _company(db_session, "CLI-ISO-A")
    await _company(db_session, "CLI-ISO-B")
    customer_a = Customer(code="CLI-A", name="Client A", company_id=company_a.id)
    db_session.add(customer_a)
    await db_session.flush()

    auth_a = await _auth(api_client, "cli-iso-a@exemple.com")
    auth_b = await _auth(api_client, "cli-iso-b@exemple.com")

    own = await api_client.get("/api/v1/customers", headers=auth_a)
    assert {row["code"] for row in own.json()["items"]} == {"CLI-A"}
    other = await api_client.get("/api/v1/customers", headers=auth_b)
    assert other.json()["items"] == []
    assert (await api_client.get(f"/api/v1/customers/{customer_a.id}", headers=auth_b)).status_code == 404
    assert (
        await api_client.patch(f"/api/v1/customers/{customer_a.id}", headers=auth_b, json={"name": "X"})
    ).status_code == 404


@pytest.mark.asyncio
async def test_permissions_are_enforced_with_view_only_role(api_client, db_session):
    company, _, _ = await _company(db_session, "CLI-PERM", ["customers:view"])
    customer = Customer(code="CLI-VIEW", name="Lecture seule", company_id=company.id)
    db_session.add(customer)
    await db_session.flush()
    auth = await _auth(api_client, "cli-perm@exemple.com")

    assert (await api_client.get("/api/v1/customers", headers=auth)).status_code == 200
    assert (
        await api_client.post("/api/v1/customers", headers=auth, json={"code": "CLI-X", "name": "Refusé"})
    ).status_code == 403
    assert (
        await api_client.patch(f"/api/v1/customers/{customer.id}", headers=auth, json={"name": "Refusé"})
    ).status_code == 403
    assert (await api_client.delete(f"/api/v1/customers/{customer.id}", headers=auth)).status_code == 403
    assert (await api_client.get("/api/v1/customers/export", headers=auth)).status_code == 403
    assert (
        await api_client.post(f"/api/v1/customers/{customer.id}/payments", headers=auth, json={"amount": "10"})
    ).status_code == 403


@pytest.mark.asyncio
async def test_balances_are_hidden_without_view_balances(api_client, db_session):
    company, site, _ = await _company(db_session, "CLI-SENS", ["customers:view"])
    customer = Customer(code="CLI-SENS", name="Solde caché", company_id=company.id)
    db_session.add(customer)
    await db_session.flush()
    db_session.add(_make_invoice(company, site, customer))
    await db_session.flush()
    auth = await _auth(api_client, "cli-sens@exemple.com")

    detail = await api_client.get(f"/api/v1/customers/{customer.id}", headers=auth)
    assert detail.status_code == 200, detail.text
    assert "balance" not in detail.json()

    listing = await api_client.get("/api/v1/customers", headers=auth)
    assert listing.status_code == 200
    assert "balance" not in listing.json()["items"][0]

    assert (await api_client.get(f"/api/v1/customers/{customer.id}/statement", headers=auth)).status_code == 403
    assert (await api_client.get(f"/api/v1/customers/{customer.id}/aging", headers=auth)).status_code == 403
    assert (await api_client.get("/api/v1/customers/aging", headers=auth)).status_code == 403
    export = await api_client.get("/api/v1/customers/export", headers=auth)
    assert export.status_code == 403


@pytest.mark.asyncio
async def test_invoice_and_payment_lists_require_view_balances(api_client, db_session):
    """Factures/paiements d'un client : 403 sans `customers:view_balances`, 200 avec."""
    company, site, user = await _company(db_session, "CLI-LIST", ["customers:view", "customers:update"])
    customer = Customer(code="CLI-LIST", name="Liste protégée", company_id=company.id)
    db_session.add(customer)
    await db_session.flush()
    invoice = _make_invoice(company, site, customer, code="FA-LIST", total="1000")
    db_session.add(invoice)
    await db_session.flush()
    db_session.add(
        InvoicePayment(
            invoice_id=invoice.id,
            customer_id=customer.id,
            company_id=company.id,
            site_id=site.id,
            amount=Decimal("250"),
            paid_by_id=user.id,
        )
    )
    await db_session.flush()

    cashier = await _auth(api_client, "cli-list@exemple.com")
    invoices = await api_client.get(f"/api/v1/customers/{customer.id}/invoices", headers=cashier)
    assert invoices.status_code == 403, invoices.text
    payments = await api_client.get(f"/api/v1/customers/{customer.id}/payments", headers=cashier)
    assert payments.status_code == 403, payments.text

    # Le comptable détient `customers:view_balances`.
    accountant_company = await make_company(db_session, "CLI-LIST-ACC")
    accountant_site = await make_site(db_session, accountant_company)
    accountant_role = await make_role(db_session, "cli_list_acc_role", CUSTOMER_PERMS, accountant_company.id)
    await make_user(
        db_session,
        "cli-list-acc@exemple.com",
        role=accountant_role,
        company=accountant_company,
        site=accountant_site,
    )
    accountant_customer = Customer(code="CLI-ACC", name="Client comptable", company_id=accountant_company.id)
    db_session.add(accountant_customer)
    await db_session.flush()
    accountant_invoice = _make_invoice(
        accountant_company, accountant_site, accountant_customer, code="FA-ACC", total="500"
    )
    db_session.add(accountant_invoice)
    await db_session.flush()
    accountant = await _auth(api_client, "cli-list-acc@exemple.com")

    listed_invoices = await api_client.get(f"/api/v1/customers/{accountant_customer.id}/invoices", headers=accountant)
    assert listed_invoices.status_code == 200, listed_invoices.text
    assert listed_invoices.json()["items"][0]["code"] == "FA-ACC"
    assert listed_invoices.json()["items"][0]["remaining_amount"] == "500.00"

    listed_payments = await api_client.get(f"/api/v1/customers/{accountant_customer.id}/payments", headers=accountant)
    assert listed_payments.status_code == 200, listed_payments.text
    assert listed_payments.json()["items"] == []

    # Client d'une autre société : 404, même avec toutes les permissions.
    foreign = await api_client.get(f"/api/v1/customers/{customer.id}/invoices", headers=accountant)
    assert foreign.status_code == 404, foreign.text
    foreign_payments = await api_client.get(f"/api/v1/customers/{customer.id}/payments", headers=accountant)
    assert foreign_payments.status_code == 404, foreign_payments.text


@pytest.mark.asyncio
async def test_credit_limit_is_checked_and_exceeded_returns_400(api_client, db_session):
    company, site, _ = await _company(db_session, "CLI-CREDIT")
    auth = await _auth(api_client, "cli-credit@exemple.com")
    created = await api_client.post(
        "/api/v1/customers",
        headers=auth,
        json={"code": "CLI-CREDIT", "name": "Crédit", "credit_limit": "1000"},
    )
    assert created.status_code == 201, created.text
    customer_id = created.json()["id"]
    customer = await db_session.get(Customer, customer_id)

    ok = await api_client.post(f"/api/v1/customers/{customer_id}/credit-check", headers=auth, json={"amount": "500"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["allowed"] is True

    exceeded = await api_client.post(
        f"/api/v1/customers/{customer_id}/credit-check", headers=auth, json={"amount": "1500"}
    )
    assert exceeded.status_code == 400, exceeded.text
    assert "Plafond" in exceeded.json()["detail"]

    db_session.add(_make_invoice(company, site, customer, code="FA-CREDIT", total="800"))
    await db_session.flush()
    again = await api_client.post(f"/api/v1/customers/{customer_id}/credit-check", headers=auth, json={"amount": "300"})
    assert again.status_code == 400, again.text


@pytest.mark.asyncio
async def test_passage_customer_cannot_be_modified_or_deleted(api_client, db_session):
    company, _, _ = await _company(db_session, "CLI-PASSAGE")
    passage = Customer(
        code="PASSAGE",
        company_id=company.id,
        name="Client de passage",
        is_passage=True,
        credit_limit=Decimal("0"),
        payment_terms_days=0,
    )
    db_session.add(passage)
    await db_session.flush()
    auth = await _auth(api_client, "cli-passage@exemple.com")

    detail = await api_client.get(f"/api/v1/customers/{passage.id}", headers=auth)
    assert detail.status_code == 200
    assert detail.json()["is_passage"] is True

    patched = await api_client.patch(f"/api/v1/customers/{passage.id}", headers=auth, json={"name": "Autre nom"})
    assert patched.status_code == 400, patched.text
    deleted = await api_client.delete(f"/api/v1/customers/{passage.id}", headers=auth)
    assert deleted.status_code == 400, deleted.text
    assert (await api_client.get(f"/api/v1/customers/{passage.id}", headers=auth)).status_code == 200


@pytest.mark.asyncio
async def test_partial_payments_statement_and_aging(api_client, db_session):
    company, site, _ = await _company(db_session, "CLI-PAY")
    customer = Customer(code="CLI-PAY", name="Payeur", company_id=company.id, credit_limit=Decimal("5000"))
    db_session.add(customer)
    await db_session.flush()
    invoice = _make_invoice(company, site, customer, code="FA-PAY", total="1000")
    db_session.add(invoice)
    await db_session.flush()
    auth = await _auth(api_client, "cli-pay@exemple.com")

    paid = await api_client.post(
        f"/api/v1/customers/{customer.id}/payments",
        headers=auth,
        json={"amount": "400", "allocations": [{"invoice_id": invoice.id, "amount": "400"}]},
    )
    assert paid.status_code == 201, paid.text
    assert paid.json()["allocated"] == "400.00"
    assert paid.json()["balance"] == "600.00"

    detail = await api_client.get(f"/api/v1/customers/{customer.id}", headers=auth)
    assert detail.json()["balance"] == "600.00"

    too_much = await api_client.post(
        f"/api/v1/customers/{customer.id}/payments",
        headers=auth,
        json={"amount": "700", "allocations": [{"invoice_id": invoice.id, "amount": "700"}]},
    )
    assert too_much.status_code == 400, too_much.text

    statement = await api_client.get(f"/api/v1/customers/{customer.id}/statement", headers=auth)
    assert statement.status_code == 200, statement.text
    data = statement.json()
    assert data["total_invoiced"] == "1000.00"
    assert data["total_paid"] == "400.00"
    assert data["balance"] == "600.00"
    assert {entry["type"] for entry in data["entries"]} == {"invoice", "payment"}

    aging = await api_client.get(f"/api/v1/customers/{customer.id}/aging", headers=auth)
    assert aging.status_code == 200, aging.text
    assert aging.json()["bucket_1_30"] == "600.00"
    assert aging.json()["total"] == "600.00"


@pytest.mark.asyncio
async def test_explicit_deposit_accepts_surplus_and_balance_is_not_stored(api_client, db_session):
    """Acompte explicite : le surplus devient un dépôt ; aucun solde en colonne."""
    assert "outstanding_balance" not in Customer.__table__.columns
    assert "tax_regime_code" not in Customer.__table__.columns
    assert str(Customer.__table__.columns["credit_limit"].type) == "NUMERIC(14, 2)"

    company, _, _ = await _company(db_session, "CLI-DEP")
    customer = Customer(code="CLI-DEP", name="Acompte", company_id=company.id)
    db_session.add(customer)
    await db_session.flush()
    auth = await _auth(api_client, "cli-dep@exemple.com")

    missing_allocations = await api_client.post(
        f"/api/v1/customers/{customer.id}/payments", headers=auth, json={"amount": "300"}
    )
    assert missing_allocations.status_code == 400, missing_allocations.text

    deposit = await api_client.post(
        f"/api/v1/customers/{customer.id}/payments",
        headers=auth,
        json={"amount": "300", "is_deposit": True},
    )
    assert deposit.status_code == 201, deposit.text
    body = deposit.json()
    assert body["deposit_id"] is not None
    assert body["unallocated"] == "300.00"
    assert body["balance"] == "-300.00"


@pytest.mark.asyncio
async def test_decimal_balance_invoice_payment_credit_note_then_deposit(api_client, db_session):
    """1000 - 400 - 100 = 500 en Decimal ; surplus refusé ; acompte explicite accepté."""
    company, site, user = await _company(db_session, "CLI-DECIMAL")
    customer = Customer(code="CLI-DECIMAL", name="Decimal", company_id=company.id, credit_limit=Decimal("5000"))
    db_session.add(customer)
    await db_session.flush()
    invoice = _make_invoice(company, site, customer, code="FA-DEC", total="1000")
    db_session.add(invoice)
    await db_session.flush()
    auth = await _auth(api_client, "cli-decimal@exemple.com")

    paid = await api_client.post(
        f"/api/v1/customers/{customer.id}/payments",
        headers=auth,
        json={"amount": "400", "allocations": [{"invoice_id": invoice.id, "amount": "400"}]},
    )
    assert paid.status_code == 201, paid.text
    assert paid.json()["balance"] == "600.00"

    db_session.add(
        CustomerCreditNote(
            customer_id=customer.id,
            company_id=company.id,
            site_id=site.id,
            reference="AV-001",
            amount=Decimal("100"),
            status="issued",
            issued_by_id=user.id,
            invoice_id=invoice.id,
        )
    )
    await db_session.flush()

    balance = await customers_service.customer_balance(db_session, customer)
    assert balance == Decimal("500.00")

    detail = await api_client.get(f"/api/v1/customers/{customer.id}", headers=auth)
    assert detail.status_code == 200, detail.text
    assert detail.json()["balance"] == "500.00"

    overpay = await api_client.post(
        f"/api/v1/customers/{customer.id}/payments",
        headers=auth,
        json={"amount": "700", "allocations": [{"invoice_id": invoice.id, "amount": "700"}]},
    )
    assert overpay.status_code == 400, overpay.text
    assert "restant dû" in overpay.json()["detail"]

    deposit = await api_client.post(
        f"/api/v1/customers/{customer.id}/payments",
        headers=auth,
        json={"amount": "200", "is_deposit": True},
    )
    assert deposit.status_code == 201, deposit.text
    assert deposit.json()["unallocated"] == "200.00"
    assert deposit.json()["balance"] == "300.00"


async def _journal_payment(db_session) -> tuple[Customer, Invoice, InvoicePayment]:
    company = await make_company(db_session, f"JRN-{uuid.uuid4().hex[:8].upper()}")
    site = await make_site(db_session, company)
    user = await make_user(db_session, f"jrn-{uuid.uuid4().hex[:8]}@exemple.com")
    customer = Customer(code="JRN-CLI", name="Journal", company_id=company.id)
    db_session.add(customer)
    await db_session.flush()
    invoice = _make_invoice(company, site, customer, code="FA-JRN", total="500")
    db_session.add(invoice)
    await db_session.flush()
    payment = InvoicePayment(
        invoice_id=invoice.id,
        customer_id=customer.id,
        company_id=company.id,
        site_id=site.id,
        amount=Decimal("100"),
        paid_by_id=user.id,
    )
    db_session.add(payment)
    await db_session.flush()
    return customer, invoice, payment


@pytest.mark.asyncio
async def test_journal_trigger_blocks_update_and_delete(db_session):
    """Le trigger refuse UPDATE et DELETE sur le journal des créances."""
    _, _, payment = await _journal_payment(db_session)

    with pytest.raises(DBAPIError, match="append-only"):
        async with db_session.begin_nested():
            await db_session.execute(
                text("UPDATE invoice_payments SET amount = amount WHERE id = :id"), {"id": payment.id}
            )

    with pytest.raises(DBAPIError, match="append-only"):
        async with db_session.begin_nested():
            await db_session.execute(text("DELETE FROM invoice_payments WHERE id = :id"), {"id": payment.id})


@pytest.mark.asyncio
async def test_casse_app_cannot_update_or_delete_the_journal(db_session):
    """REVOKE : le rôle applicatif n'a ni UPDATE ni DELETE sur le journal."""
    with pytest.raises(DBAPIError, match="permission denied"):
        async with db_session.begin_nested():
            await db_session.execute(text("SET ROLE casse_app"))
            await db_session.execute(text("UPDATE invoice_payments SET amount = amount WHERE false"))

    with pytest.raises(DBAPIError, match="permission denied"):
        async with db_session.begin_nested():
            await db_session.execute(text("SET ROLE casse_app"))
            await db_session.execute(text("DELETE FROM invoice_payments WHERE false"))


@pytest.mark.asyncio
async def test_concurrent_credit_limits_allow_only_one(test_database_url):
    """Deux créances simultanées (connexions distinctes) : une seule passe le plafond."""
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    code = f"CC-{uuid.uuid4().hex[:8].upper()}"
    try:
        async with maker() as setup:
            company = await make_company(setup, code)
            site = await make_site(setup, company)
            user = await make_user(setup, f"{code.lower()}@exemple.com")
            customer = Customer(code=code, name="Concurrence", company_id=company.id, credit_limit=Decimal("1000"))
            setup.add(customer)
            await setup.commit()
            company_id, site_id, customer_id, user_id = company.id, site.id, customer.id, user.id

        ctx = SimpleNamespace(
            user=SimpleNamespace(id=user_id), company_id=company_id, site_id=site_id, is_superuser=True
        )
        payload = SimpleNamespace(amount=Decimal("600"), code=None, due_date=None, notes=None)
        locked = asyncio.Event()
        release = asyncio.Event()
        results: list[str] = []

        async def attempt(*, hold: bool) -> None:
            async with maker() as session:
                try:
                    await customers_service.record_receivable(session, ctx, customer_id, payload)
                except CustomerError:
                    await session.rollback()
                    results.append("refused")
                    return
                if hold:
                    locked.set()
                    await release.wait()
                await session.commit()
                results.append("accepted")

        first = asyncio.create_task(attempt(hold=True))
        await asyncio.wait_for(locked.wait(), timeout=5)
        second = asyncio.create_task(attempt(hold=False))
        await asyncio.sleep(0.2)
        release.set()
        await asyncio.gather(first, second)

        assert sorted(results) == ["accepted", "refused"]
        async with maker() as check:
            count = (
                await check.execute(select(func.count()).select_from(Invoice).where(Invoice.company_id == company_id))
            ).scalar()
            assert count == 1
            await check.execute(delete(Invoice).where(Invoice.company_id == company_id))
            await check.execute(delete(Customer).where(Customer.company_id == company_id))
            await check.execute(delete(Site).where(Site.company_id == company_id))
            await check.execute(delete(Company).where(Company.id == company_id))
            await check.commit()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_passage_customer_credit_sale_is_refused(api_client, db_session):
    company, _, _ = await _company(db_session, "CLI-PASSAGE-CR")
    passage = Customer(
        code="PASSAGE",
        company_id=company.id,
        name="Client de passage",
        is_passage=True,
        credit_limit=Decimal("0"),
        payment_terms_days=0,
    )
    db_session.add(passage)
    await db_session.flush()
    auth = await _auth(api_client, "cli-passage-cr@exemple.com")

    refused = await api_client.post(f"/api/v1/customers/{passage.id}/receivables", headers=auth, json={"amount": "100"})
    assert refused.status_code == 400, refused.text
    assert "passage" in refused.json()["detail"].lower()

    with pytest.raises(CustomerError, match="passage"):
        await customers_service.record_receivable(
            db_session,
            SimpleNamespace(user=SimpleNamespace(id=1), company_id=company.id, site_id=None, is_superuser=True),
            passage.id,
            SimpleNamespace(amount=Decimal("100"), code=None, due_date=None, notes=None),
        )


@pytest.mark.asyncio
async def test_concurrent_payments_on_same_invoice_allow_only_one(test_database_url):
    """Deux paiements simultanés (connexions distinctes) : un seul est accepté.

    Le verrou `FOR UPDATE` sur la facture sérialise les deux transactions : la
    seconde relit le restant dû depuis le journal après le commit de la première.
    """
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    code = f"CP-{uuid.uuid4().hex[:8].upper()}"
    try:
        async with maker() as setup:
            company = await make_company(setup, code)
            site = await make_site(setup, company)
            user = await make_user(setup, f"{code.lower()}@exemple.com")
            customer = Customer(code=code, name="Paiements concurrents", company_id=company.id)
            setup.add(customer)
            await setup.flush()
            invoice = _make_invoice(company, site, customer, code=f"FA-{code}", total="1000")
            setup.add(invoice)
            await setup.commit()
            company_id, customer_id, invoice_id, user_id = company.id, customer.id, invoice.id, user.id

        def payment_payload(amount: str):
            return SimpleNamespace(
                amount=Decimal(amount),
                allocations=[SimpleNamespace(invoice_id=invoice_id, amount=Decimal(amount))],
                is_deposit=False,
                payment_date=None,
                payment_method_id=None,
                reference=None,
                notes=None,
            )

        ctx = SimpleNamespace(user=SimpleNamespace(id=user_id), company_id=company_id, site_id=None, is_superuser=True)
        locked = asyncio.Event()
        release = asyncio.Event()
        results: list[str] = []

        async def attempt(*, hold: bool) -> None:
            async with maker() as session:
                customer = await session.get(Customer, customer_id)
                try:
                    await customers_service.record_payment(session, ctx, customer, payment_payload("600"))
                except CustomerError:
                    await session.rollback()
                    results.append("refused")
                    return
                if hold:
                    locked.set()
                    await release.wait()
                await session.commit()
                results.append("accepted")

        first = asyncio.create_task(attempt(hold=True))
        await asyncio.wait_for(locked.wait(), timeout=5)
        second = asyncio.create_task(attempt(hold=False))
        await asyncio.sleep(0.2)
        release.set()
        await asyncio.gather(first, second)

        assert sorted(results) == ["accepted", "refused"]
        async with maker() as check:
            payments = (
                await check.execute(
                    select(func.coalesce(func.sum(InvoicePayment.amount), 0)).where(
                        InvoicePayment.invoice_id == invoice_id
                    )
                )
            ).scalar()
            assert Decimal(str(payments)) == Decimal("600")
            stored = await check.get(Invoice, invoice_id)
            assert stored.paid_amount == Decimal("600.00")
            assert stored.remaining_amount == Decimal("400.00")
            # Nettoyage : le journal est append-only, on neutralise le trigger
            # seulement dans cette transaction de test (base de test dédiée).
            await check.execute(text("SET LOCAL session_replication_role = replica"))
            await check.execute(delete(InvoicePayment).where(InvoicePayment.company_id == company_id))
            await check.execute(delete(Invoice).where(Invoice.company_id == company_id))
            await check.execute(delete(Customer).where(Customer.company_id == company_id))
            await check.execute(delete(Site).where(Site.company_id == company_id))
            await check.execute(delete(Company).where(Company.id == company_id))
            await check.commit()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_invoice_cache_matches_journal_after_payment_credit_and_reverse(db_session):
    """Le cache payé/restant de la facture reste égal au calcul depuis le journal."""
    company, site, user = await _company(db_session, "CLI-CACHE")
    customer = Customer(code="CLI-CACHE", name="Cache facture", company_id=company.id)
    db_session.add(customer)
    await db_session.flush()
    invoice = _make_invoice(company, site, customer, code="FA-CACHE", total="1000")
    db_session.add(invoice)
    await db_session.flush()

    ctx = SimpleNamespace(user=SimpleNamespace(id=user.id), company_id=company.id, site_id=site.id, is_superuser=True)
    payload = SimpleNamespace(
        amount=Decimal("400"),
        allocations=[SimpleNamespace(invoice_id=invoice.id, amount=Decimal("400"))],
        is_deposit=False,
        payment_date=None,
        payment_method_id=None,
        reference=None,
        notes=None,
    )
    await customers_service.record_payment(db_session, ctx, customer, payload)
    await db_session.flush()

    async def assert_cache_matches_journal() -> tuple[Decimal, Decimal, Decimal]:
        paid, credited, remaining = await customers_service.invoice_journal_state(db_session, invoice)
        await db_session.refresh(invoice)
        assert invoice.paid_amount == paid
        assert invoice.remaining_amount == remaining
        return paid, credited, remaining

    assert await assert_cache_matches_journal() == (Decimal("400.00"), Decimal("0"), Decimal("600.00"))

    db_session.add(
        CustomerCreditNote(
            customer_id=customer.id,
            company_id=company.id,
            site_id=site.id,
            reference="AV-CACHE",
            amount=Decimal("100"),
            status="issued",
            issued_by_id=user.id,
            invoice_id=invoice.id,
        )
    )
    await db_session.flush()
    await customers_service.recompute_invoice_cache(db_session, invoice)
    assert await assert_cache_matches_journal() == (Decimal("400.00"), Decimal("100.00"), Decimal("500.00"))

    # Écriture inverse : un paiement négatif au journal (append-only), puis
    # réalignement du cache. Jamais d'UPDATE ni de DELETE du journal.
    db_session.add(
        InvoicePayment(
            invoice_id=invoice.id,
            customer_id=customer.id,
            company_id=company.id,
            site_id=site.id,
            amount=Decimal("-200"),
            paid_by_id=user.id,
        )
    )
    await db_session.flush()
    await customers_service.recompute_invoice_cache(db_session, invoice)
    assert await assert_cache_matches_journal() == (Decimal("200.00"), Decimal("100.00"), Decimal("700.00"))


@pytest.mark.asyncio
async def test_export_never_contains_balance_without_view_balances(api_client, db_session):
    company, _, _ = await _company(db_session, "CLI-EXP", ["customers:view", "customers:export"])
    db_session.add(Customer(code="CLI-EXP", name="Export", company_id=company.id))
    await db_session.flush()
    auth = await _auth(api_client, "cli-exp@exemple.com")

    export = await api_client.get("/api/v1/customers/export", headers=auth)
    assert export.status_code == 200, export.text
    assert "balance" not in export.text
    assert "CLI-EXP" in export.text


@pytest.mark.asyncio
async def test_audit_does_not_store_phone_or_email(api_client, db_session, caplog):
    caplog.set_level(logging.DEBUG)
    company, _, _ = await _company(db_session, "CLI-AUDIT")
    auth = await _auth(api_client, "cli-audit@exemple.com")
    secret_email = "secret-client@exemple.com"
    secret_phone = "+22670001122"

    created = await api_client.post(
        "/api/v1/customers",
        headers=auth,
        json={"code": "CLI-AUDIT", "name": "Audit", "email": secret_email, "phone": secret_phone},
    )
    assert created.status_code == 201, created.text
    patched = await api_client.patch(
        f"/api/v1/customers/{created.json()['id']}",
        headers=auth,
        json={"email": secret_email, "phone": secret_phone},
    )
    assert patched.status_code == 200, patched.text

    entries = (
        (
            await db_session.execute(
                select(AuditEntry).where(AuditEntry.company_id == company.id, AuditEntry.action.like("customers.%"))
            )
        )
        .scalars()
        .all()
    )
    assert entries
    for entry in entries:
        blob = f"{entry.description or ''} {entry.details or ''}"
        assert secret_email not in blob
        assert secret_phone not in blob
    assert secret_email not in caplog.text
    assert secret_phone not in caplog.text
