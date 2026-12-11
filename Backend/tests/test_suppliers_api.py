"""Fournisseurs via HTTP : contacts, PATCH partiel, erreurs métier, isolation, permissions.

Couvre les trois défauts corrigés (sérialisation des contacts, `name` obligatoire
en PATCH, `SupplierError` non mappée) et les données sensibles (factures,
paiements, balance âgée, relevé) réservées aux permissions d'achats.
"""

from __future__ import annotations

import pytest

from app.models.supplier import Supplier
from tests.factories import headers, login_token, make_company, make_role, make_site, make_user

SUPPLIER_PERMS = ["suppliers:view", "suppliers:create", "suppliers:update", "suppliers:delete"]


async def _company(session, code: str, perms: list[str] | None = None):
    company = await make_company(session, code)
    site = await make_site(session, company)
    role = await make_role(session, f"{code.lower()}_role", perms or SUPPLIER_PERMS, company.id)
    user = await make_user(session, f"{code.lower()}@exemple.com", role=role, company=company, site=site)
    return company, site, user


async def _auth(api_client, email: str) -> dict[str, str]:
    return headers(await login_token(api_client, email))


@pytest.mark.asyncio
async def test_create_and_read_supplier_with_contacts(api_client, db_session):
    await _company(db_session, "SUP-CONTACT")
    auth = await _auth(api_client, "sup-contact@exemple.com")

    created = await api_client.post(
        "/api/v1/suppliers",
        headers=auth,
        json={
            "code": "FOUR-001",
            "name": "Fournisseur contacts",
            "contacts": [
                {"name": "Alice", "email": "alice@exemple.com", "is_primary": True},
                {"name": "Bob", "phone": "0102030405"},
            ],
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert [contact["name"] for contact in body["contacts"]] == ["Alice", "Bob"]
    assert body["contacts"][0]["is_primary"] is True

    detail = await api_client.get(f"/api/v1/suppliers/{body['id']}", headers=auth)
    assert detail.status_code == 200, detail.text
    data = detail.json()
    assert data["code"] == "FOUR-001"
    assert [contact["name"] for contact in data["contacts"]] == ["Alice", "Bob"]

    listing = await api_client.get("/api/v1/suppliers", headers=auth)
    assert listing.status_code == 200
    assert [row["code"] for row in listing.json()["items"]] == ["FOUR-001"]


@pytest.mark.asyncio
async def test_partial_patch_accepts_a_single_field(api_client, db_session):
    await _company(db_session, "SUP-PATCH")
    auth = await _auth(api_client, "sup-patch@exemple.com")
    created = await api_client.post(
        "/api/v1/suppliers",
        headers=auth,
        json={"code": "FOUR-PATCH", "name": "Ancien nom"},
    )
    assert created.status_code == 201, created.text
    supplier_id = created.json()["id"]

    patched = await api_client.patch(f"/api/v1/suppliers/{supplier_id}", headers=auth, json={"name": "Nouveau nom"})
    assert patched.status_code == 200, patched.text

    detail = await api_client.get(f"/api/v1/suppliers/{supplier_id}", headers=auth)
    assert detail.json()["name"] == "Nouveau nom"
    assert detail.json()["code"] == "FOUR-PATCH"


@pytest.mark.asyncio
async def test_supplier_error_is_mapped_to_400(api_client, db_session):
    await _company(db_session, "SUP-DUP")
    auth = await _auth(api_client, "sup-dup@exemple.com")
    first = await api_client.post("/api/v1/suppliers", headers=auth, json={"code": "FOUR-DUP", "name": "Premier"})
    assert first.status_code == 201, first.text

    duplicate = await api_client.post("/api/v1/suppliers", headers=auth, json={"code": "FOUR-DUP", "name": "Doublon"})
    assert duplicate.status_code == 400, duplicate.text
    assert "existe déjà" in duplicate.json()["detail"]


@pytest.mark.asyncio
async def test_suppliers_are_isolated_between_companies(api_client, db_session):
    company_a, _, _ = await _company(db_session, "SUP-ISO-A")
    await _company(db_session, "SUP-ISO-B")
    supplier_a = Supplier(code="FOUR-A", name="Fournisseur A", company_id=company_a.id)
    db_session.add(supplier_a)
    await db_session.flush()

    await _auth(api_client, "sup-iso-a@exemple.com")
    auth_b = await _auth(api_client, "sup-iso-b@exemple.com")

    listing_b = await api_client.get("/api/v1/suppliers", headers=auth_b)
    assert listing_b.status_code == 200
    assert listing_b.json()["items"] == []
    foreign = await api_client.get(f"/api/v1/suppliers/{supplier_a.id}", headers=auth_b)
    assert foreign.status_code == 404


@pytest.mark.asyncio
async def test_write_permissions_are_enforced_with_view_only_role(api_client, db_session):
    company, _, _ = await _company(db_session, "SUP-VIEW", ["suppliers:view"])
    supplier = Supplier(code="FOUR-VIEW", name="Lecture seule", company_id=company.id)
    db_session.add(supplier)
    await db_session.flush()
    auth = await _auth(api_client, "sup-view@exemple.com")

    created = await api_client.post("/api/v1/suppliers", headers=auth, json={"code": "FOUR-DENIED", "name": "Refusé"})
    assert created.status_code == 403
    patched = await api_client.patch(f"/api/v1/suppliers/{supplier.id}", headers=auth, json={"name": "Refusé"})
    assert patched.status_code == 403
    deleted = await api_client.delete(f"/api/v1/suppliers/{supplier.id}", headers=auth)
    assert deleted.status_code == 403

    detail = await api_client.get(f"/api/v1/suppliers/{supplier.id}", headers=auth)
    assert detail.status_code == 200


@pytest.mark.asyncio
async def test_sensitive_purchasing_data_requires_purchasing_permissions(api_client, db_session):
    company, _, _ = await _company(db_session, "SUP-SENS", ["suppliers:view"])
    supplier = Supplier(code="FOUR-SENS", name="Données sensibles", company_id=company.id)
    db_session.add(supplier)
    await db_session.flush()
    auth = await _auth(api_client, "sup-sens@exemple.com")

    detail = await api_client.get(f"/api/v1/suppliers/{supplier.id}", headers=auth)
    assert detail.status_code == 200, detail.text
    assert "invoices" not in detail.json()
    assert "payments" not in detail.json()

    aging = await api_client.get("/api/v1/aging", headers=auth)
    assert aging.status_code == 403, aging.text
    supplier_aging = await api_client.get(f"/api/v1/suppliers/{supplier.id}/aging", headers=auth)
    assert supplier_aging.status_code == 403, supplier_aging.text
    statement = await api_client.get(f"/api/v1/suppliers/{supplier.id}/statement", headers=auth)
    assert statement.status_code == 403, statement.text
