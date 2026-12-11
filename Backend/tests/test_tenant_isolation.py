"""Isolation multi-société : chaque endpoint de liste ne renvoie que la société active."""

from __future__ import annotations

import pytest

from app.models.category import Category
from app.models.product import Product
from tests.factories import headers, login, make_company, make_role, make_user

PERMISSIONS = ["users:view", "roles:view", "categories:view", "products:view", "products:update"]


async def _setup(api_client, db_session):
    """Deux sociétés, chacune avec son admin, ses catégories et ses articles."""
    company_a = await make_company(db_session, "ISO-A")
    company_b = await make_company(db_session, "ISO-B")
    role_a = await make_role(db_session, "iso_admin_a", PERMISSIONS, company_a.id)
    role_b = await make_role(db_session, "iso_admin_b", PERMISSIONS, company_b.id)
    await make_user(db_session, "a@exemple.com", role=role_a, company=company_a)
    await make_user(db_session, "b@exemple.com", role=role_b, company=company_b)

    category_a = Category(code="CAT-A", name="Catégorie A", company_id=company_a.id)
    category_b = Category(code="CAT-B", name="Catégorie B", company_id=company_b.id)
    db_session.add_all([category_a, category_b])
    await db_session.flush()

    db_session.add_all(
        [
            Product(
                code="ART-A",
                name="Article A",
                company_id=company_a.id,
                barcode="2000000000017",
                category_id=category_a.id,
            ),
            Product(
                code="ART-B",
                name="Article B",
                company_id=company_b.id,
                barcode="2000000000024",
                category_id=category_b.id,
            ),
        ]
    )
    await db_session.flush()

    token_a = await login_token(api_client, "a@exemple.com")
    token_b = await login_token(api_client, "b@exemple.com")
    return company_a, company_b, token_a, token_b


async def login_token(api_client, email: str) -> str:
    response = await login(api_client, email)
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


@pytest.mark.asyncio
async def test_users_list_is_isolated(api_client, db_session):
    _, _, token_a, token_b = await _setup(api_client, db_session)

    a = await api_client.get("/api/v1/users", headers=headers(token_a))
    b = await api_client.get("/api/v1/users", headers=headers(token_b))
    assert a.status_code == 200 and b.status_code == 200
    assert [u["email"] for u in a.json()["items"]] == ["a@exemple.com"]
    assert [u["email"] for u in b.json()["items"]] == ["b@exemple.com"]


@pytest.mark.asyncio
async def test_roles_list_is_isolated(api_client, db_session):
    company_a, _, token_a, _ = await _setup(api_client, db_session)
    response = await api_client.get("/api/v1/roles", headers=headers(token_a))
    assert response.status_code == 200, response.text
    codes = {role["code"] for role in response.json()}
    assert "iso_admin_a" in codes
    assert "iso_admin_b" not in codes
    company_ids = {role["company_id"] for role in response.json() if role["company_id"] is not None}
    assert company_ids == {company_a.id}


@pytest.mark.asyncio
async def test_categories_list_is_isolated(api_client, db_session):
    _, _, token_a, token_b = await _setup(api_client, db_session)
    a = await api_client.get("/api/v1/categories?tree=false", headers=headers(token_a))
    b = await api_client.get("/api/v1/categories?tree=false", headers=headers(token_b))
    assert a.status_code == 200 and b.status_code == 200
    assert {c["code"] for c in a.json()} == {"CAT-A"}
    assert {c["code"] for c in b.json()} == {"CAT-B"}


@pytest.mark.asyncio
async def test_products_list_and_detail_are_isolated(api_client, db_session):
    _, _, token_a, token_b = await _setup(api_client, db_session)
    a = await api_client.get("/api/v1/products", headers=headers(token_a))
    b = await api_client.get("/api/v1/products", headers=headers(token_b))
    assert a.status_code == 200, a.text
    assert {p["code"] for p in a.json()["items"]} == {"ART-A"}
    assert {p["code"] for p in b.json()["items"]} == {"ART-B"}

    foreign_id = b.json()["items"][0]["id"]
    detail = await api_client.get(f"/api/v1/products/{foreign_id}", headers=headers(token_a))
    assert detail.status_code == 404
    scan = await api_client.get("/api/v1/products/scan?code=2000000000024", headers=headers(token_a))
    assert scan.status_code == 404


@pytest.mark.asyncio
async def test_product_image_endpoint_is_isolated(api_client, db_session):
    """L'image se sert via une route authentifiée : 404 pour une autre société."""
    from io import BytesIO

    from PIL import Image

    _, _, token_a, token_b = await _setup(api_client, db_session)
    listing = await api_client.get("/api/v1/products", headers=headers(token_a))
    product_a = listing.json()["items"][0]

    buffer = BytesIO()
    # Source plus grande que la miniature (320 px) pour que les deux fichiers diffèrent.
    Image.new("RGB", (1200, 900), (12, 200, 90)).save(buffer, format="PNG")
    upload = await api_client.post(
        f"/api/v1/products/{product_a['id']}/image",
        files={"file": ("photo.png", buffer.getvalue(), "image/png")},
        headers=headers(token_a),
    )
    assert upload.status_code == 200, upload.text

    own = await api_client.get(f"/api/v1/products/{product_a['id']}/image", headers=headers(token_a))
    assert own.status_code == 200
    assert own.headers["content-type"] == "image/jpeg"
    assert own.content.startswith(b"\xff\xd8\xff")

    thumb = await api_client.get(f"/api/v1/products/{product_a['id']}/image?size=thumb", headers=headers(token_a))
    assert thumb.status_code == 200 and len(thumb.content) < len(own.content)

    # Même identifiant exact, mais autre société : introuvable.
    foreign = await api_client.get(f"/api/v1/products/{product_a['id']}/image", headers=headers(token_b))
    assert foreign.status_code == 404


@pytest.mark.asyncio
async def test_svg_upload_is_refused(api_client, db_session):
    _, _, token_a, _ = await _setup(api_client, db_session)
    listing = await api_client.get("/api/v1/products", headers=headers(token_a))
    product_a = listing.json()["items"][0]
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    response = await api_client.post(
        f"/api/v1/products/{product_a['id']}/image",
        files={"file": ("logo.svg", svg, "image/svg+xml")},
        headers=headers(token_a),
    )
    assert response.status_code == 400
    assert "SVG" in response.json()["detail"]


@pytest.mark.asyncio
async def test_user_without_company_sees_nothing(api_client, db_session):
    company = await make_company(db_session, "ISO-NONE")
    role = await make_role(db_session, "no_company", ["users:view"], None)
    await make_user(db_session, "orphan@exemple.com", role=role, company=None)
    await make_user(db_session, "someone@exemple.com", company=company)

    token = await login_token(api_client, "orphan@exemple.com")
    response = await api_client.get("/api/v1/users", headers=headers(token))
    assert response.status_code == 200
    assert response.json()["items"] == []
