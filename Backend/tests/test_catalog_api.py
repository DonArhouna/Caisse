"""API catalogue : catégories (arbre, cycles, profondeur) et articles (CRUD, média, étiquettes)."""

from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image

from tests.factories import headers, login, make_company, make_role, make_site, make_user

CATALOG_PERMISSIONS = [
    "categories:view",
    "categories:create",
    "categories:update",
    "categories:delete",
    "products:view",
    "products:create",
    "products:update",
    "products:delete",
    "products:export",
]

CSV_OK = (
    "SKU;Désignation;Code-barres;Prix d'achat;Prix de vente;Unité;Stock min;Actif\n"
    "IMP-1;Article importé;4006381333931;100;150;piece;2;1\n"
)


async def _setup(api_client, db_session, code: str = "CATA", permissions=None):
    company = await make_company(db_session, code)
    site = await make_site(db_session, company)
    role = await make_role(db_session, f"catalog_{code.lower()}", permissions or CATALOG_PERMISSIONS, company.id)
    await make_user(db_session, f"catalog-{code.lower()}@exemple.com", role=role, company=company, site=site)
    response = await login(api_client, f"catalog-{code.lower()}@exemple.com")
    assert response.status_code == 200, response.text
    return company, headers(response.json()["access_token"])


def png_bytes(size=(64, 64)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, (30, 90, 200)).save(buffer, format="PNG")
    return buffer.getvalue()


# ── Catégories ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_category_tree_and_update(api_client, db_session):
    _company, h = await _setup(api_client, db_session, "CAT-TREE")

    root = await api_client.post(
        "/api/v1/categories",
        json={"code": "boissons", "name": "Boissons", "color": "#2563eb", "icon": "Coffee", "sort_order": 2},
        headers=h,
    )
    assert root.status_code == 201, root.text
    root_id = root.json()["id"]
    assert root.json()["depth"] == 0

    child = await api_client.post(
        "/api/v1/categories",
        json={"code": "sodas", "name": "Sodas", "parent_id": root_id},
        headers=h,
    )
    assert child.status_code == 201, child.text
    assert child.json()["depth"] == 1

    tree = await api_client.get("/api/v1/categories", headers=h)
    assert tree.status_code == 200
    # Les codes sont normalisés en majuscules par le service.
    assert tree.json()[0]["children"][0]["code"] == "SODAS"

    moved = await api_client.patch(f"/api/v1/categories/{child.json()['id']}", json={"name": "Sodas & jus"}, headers=h)
    assert moved.status_code == 200 and moved.json()["name"] == "Sodas & jus"


@pytest.mark.asyncio
async def test_category_cycle_and_depth_are_refused(api_client, db_session):
    _company, h = await _setup(api_client, db_session, "CAT-CYCLE")
    created = []
    parent_id = None
    for index in range(4):
        response = await api_client.post(
            "/api/v1/categories",
            json={"code": f"n{index}", "name": f"Niveau {index}", "parent_id": parent_id},
            headers=h,
        )
        assert response.status_code == 201, response.text
        created.append(response.json())
        parent_id = response.json()["id"]

    too_deep = await api_client.post(
        "/api/v1/categories", json={"code": "n4", "name": "Trop profond", "parent_id": parent_id}, headers=h
    )
    assert too_deep.status_code == 400
    assert "Profondeur" in too_deep.json()["detail"]

    cycle = await api_client.patch(
        f"/api/v1/categories/{created[0]['id']}", json={"parent_id": created[-1]["id"]}, headers=h
    )
    assert cycle.status_code == 400
    assert "descendant" in cycle.json()["detail"]


@pytest.mark.asyncio
async def test_category_delete_is_refused_with_children_or_products(api_client, db_session):
    _company, h = await _setup(api_client, db_session, "CAT-DEL")
    root = (
        await api_client.post("/api/v1/categories", json={"code": "epicerie", "name": "Épicerie"}, headers=h)
    ).json()
    await api_client.post(
        "/api/v1/categories", json={"code": "pates", "name": "Pâtes", "parent_id": root["id"]}, headers=h
    )

    guarded = await api_client.delete(f"/api/v1/categories/{root['id']}", headers=h)
    assert guarded.status_code == 400
    assert "sous-catégories" in guarded.json()["detail"]

    # Une catégorie sans enfant mais avec un article est protégée aussi.
    leaf = (await api_client.post("/api/v1/categories", json={"code": "vide", "name": "Vide"}, headers=h)).json()
    product = await api_client.post(
        "/api/v1/products", json={"code": "ART-DEL", "name": "Article", "category_id": leaf["id"]}, headers=h
    )
    assert product.status_code == 201, product.text
    blocked = await api_client.delete(f"/api/v1/categories/{leaf['id']}", headers=h)
    assert blocked.status_code == 400
    assert "article" in blocked.json()["detail"]


# ── Articles ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_product_auto_barcode_scan_and_duplicates(api_client, db_session):
    _company, h = await _setup(api_client, db_session, "PROD-A")

    first = await api_client.post("/api/v1/products", json={"code": "ART-1", "name": "Riz 5kg"}, headers=h)
    assert first.status_code == 201, first.text
    payload = first.json()
    assert payload["barcode"] and len(payload["barcode"]) == 13
    assert payload["barcode_type"] == "ean13"

    second = await api_client.post("/api/v1/products", json={"code": "ART-2", "name": "Huile 1L"}, headers=h)
    assert second.status_code == 201
    assert second.json()["barcode"] != payload["barcode"]

    duplicate = await api_client.post("/api/v1/products", json={"code": "ART-1", "name": "Doublon"}, headers=h)
    assert duplicate.status_code == 400
    assert "existe déjà" in duplicate.json()["detail"]

    scan = await api_client.get(f"/api/v1/products/scan?code={payload['barcode']}", headers=h)
    assert scan.status_code == 200
    assert scan.json()["code"] == "ART-1"

    missing = await api_client.get("/api/v1/products/scan?code=9999999999999", headers=h)
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_product_manual_barcode_validation(api_client, db_session):
    _company, h = await _setup(api_client, db_session, "PROD-BAR")

    invalid = await api_client.post(
        "/api/v1/products", json={"code": "ART-BAD", "name": "Mauvais", "barcode": "4006381333932"}, headers=h
    )
    assert invalid.status_code == 400
    assert "contrôle" in invalid.json()["detail"]

    valid = await api_client.post(
        "/api/v1/products", json={"code": "ART-OK", "name": "Bon", "barcode": "4006381333931"}, headers=h
    )
    assert valid.status_code == 201
    assert valid.json()["barcode"] == "4006381333931"

    conflict = await api_client.post(
        "/api/v1/products", json={"code": "ART-OK2", "name": "Conflit", "barcode": "4006381333931"}, headers=h
    )
    assert conflict.status_code == 400
    assert "déjà utilisé" in conflict.json()["detail"]


@pytest.mark.asyncio
async def test_product_list_search_filters_and_pagination(api_client, db_session):
    _company, h = await _setup(api_client, db_session, "PROD-LIST")
    for index in range(3):
        created = await api_client.post(
            "/api/v1/products",
            json={
                "code": f"LIST-{index}",
                "name": f"Produit {index}",
                "sale_price": 1000 + index,
                "stock_min": 5,
            },
            headers=h,
        )
        assert created.status_code == 201, created.text

    page = await api_client.get("/api/v1/products?page=1&page_size=2&sort=sale_price&order=desc", headers=h)
    assert page.status_code == 200
    body = page.json()
    assert body["total"] == 3 and len(body["items"]) == 2 and body["pages"] == 2
    assert body["items"][0]["sale_price"] in ("1002.00", "1002")

    search = await api_client.get("/api/v1/products?search=LIST-1", headers=h)
    assert search.json()["total"] == 1

    low = await api_client.get("/api/v1/products?low_stock=true", headers=h)
    assert low.json()["total"] == 3

    inactive = await api_client.patch(
        f"/api/v1/products/{body['items'][0]['id']}", json={"is_active": False}, headers=h
    )
    assert inactive.status_code == 200 and inactive.json()["is_active"] is False
    assert (await api_client.get("/api/v1/products?is_active=false", headers=h)).json()["total"] == 1


@pytest.mark.asyncio
async def test_product_update_and_soft_delete(api_client, db_session):
    _company, h = await _setup(api_client, db_session, "PROD-UPD")
    product = (await api_client.post("/api/v1/products", json={"code": "UPD-1", "name": "Avant"}, headers=h)).json()

    updated = await api_client.patch(
        f"/api/v1/products/{product['id']}", json={"name": "Après", "sale_price": 2500}, headers=h
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Après"
    assert updated.json()["sale_price"] in ("2500.00", "2500")

    removed = await api_client.delete(f"/api/v1/products/{product['id']}", headers=h)
    assert removed.status_code == 204
    assert (await api_client.get(f"/api/v1/products/{product['id']}", headers=h)).status_code == 404


@pytest.mark.asyncio
async def test_product_image_upload_and_cache_headers(api_client, db_session):
    _company, h = await _setup(api_client, db_session, "PROD-IMG")
    product = (
        await api_client.post("/api/v1/products", json={"code": "IMG-1", "name": "Avec image"}, headers=h)
    ).json()

    upload = await api_client.post(
        f"/api/v1/products/{product['id']}/image",
        files={"file": ("photo.png", png_bytes(), "image/png")},
        headers=h,
    )
    assert upload.status_code == 200, upload.text
    body = upload.json()
    assert body["image_url"] and body["image_thumbnail_url"]
    assert body["image_url"].startswith("/api/v1/media/products/")

    media = await api_client.get(body["image_url"])
    assert media.status_code == 200
    assert media.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert media.headers["content-type"] == "image/jpeg"

    invalid = await api_client.post(
        f"/api/v1/products/{product['id']}/image",
        files={"file": ("fake.jpg", b"pas une image", "image/jpeg")},
        headers=h,
    )
    assert invalid.status_code == 400

    cleared = await api_client.delete(f"/api/v1/products/{product['id']}/image", headers=h)
    assert cleared.status_code == 200 and cleared.json()["image_url"] is None


@pytest.mark.asyncio
async def test_barcode_and_qr_endpoints(api_client, db_session):
    _company, h = await _setup(api_client, db_session, "PROD-BC")
    product = (
        await api_client.post("/api/v1/products", json={"code": "BC-1", "name": "Code-barres"}, headers=h)
    ).json()

    png = await api_client.get(f"/api/v1/products/{product['id']}/barcode.png", headers=h)
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    assert png.content.startswith(b"\x89PNG")

    svg = await api_client.get(f"/api/v1/products/{product['id']}/barcode.svg", headers=h)
    assert svg.status_code == 200 and b"<svg" in svg.content

    qr = await api_client.get(f"/api/v1/products/{product['id']}/qrcode.png", headers=h)
    assert qr.status_code == 200 and qr.content.startswith(b"\x89PNG")

    qr_svg = await api_client.get(f"/api/v1/products/{product['id']}/qrcode.svg", headers=h)
    assert qr_svg.status_code == 200 and b"<svg" in qr_svg.content

    regenerated = await api_client.post(f"/api/v1/products/{product['id']}/barcode", headers=h)
    assert regenerated.status_code == 200
    assert regenerated.json()["barcode"] != product["barcode"]


@pytest.mark.asyncio
async def test_labels_pdf_endpoint(api_client, db_session):
    _company, h = await _setup(api_client, db_session, "PROD-LAB")
    product = (
        await api_client.post(
            "/api/v1/products", json={"code": "LAB-1", "name": "Étiquette", "sale_price": 1500}, headers=h
        )
    ).json()

    response = await api_client.post(
        "/api/v1/products/labels.pdf",
        json={"items": [{"product_id": product["id"], "quantity": 3}], "sheet_format": "a4_3x8"},
        headers=h,
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")

    formats = await api_client.get("/api/v1/products/sheet-formats", headers=h)
    assert formats.status_code == 200
    assert {fmt["code"] for fmt in formats.json()} >= {"a4_3x8", "a4_3x7"}


@pytest.mark.asyncio
async def test_export_and_import_endpoints(api_client, db_session):
    _company, h = await _setup(api_client, db_session, "PROD-IO")
    await api_client.post("/api/v1/products", json={"code": "EXP-1", "name": "Exportable"}, headers=h)

    csv_export = await api_client.get("/api/v1/products/export.csv", headers=h)
    assert csv_export.status_code == 200
    assert "EXP-1" in csv_export.content.decode("utf-8-sig")

    xlsx_export = await api_client.get("/api/v1/products/export.xlsx", headers=h)
    assert xlsx_export.status_code == 200
    assert xlsx_export.content.startswith(b"PK")

    imported = await api_client.post(
        "/api/v1/products/import",
        files={"file": ("articles.csv", CSV_OK.encode("utf-8"), "text/csv")},
        headers=h,
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["created"] == 1

    broken = CSV_OK + "IMP-2;;;zzz\n"
    report = await api_client.post(
        "/api/v1/products/import",
        files={"file": ("articles.csv", broken.encode("utf-8"), "text/csv")},
        headers=h,
    )
    assert report.status_code == 200
    assert report.json()["ok"] is False
    assert report.json()["errors"][0]["line"] == 3


@pytest.mark.asyncio
async def test_permissions_are_enforced(api_client, db_session):
    company, _ = await _setup(api_client, db_session, "PROD-PERM")
    limited_role = await make_role(db_session, "cashier_like", ["categories:view"], company.id)
    await make_user(db_session, "limited@exemple.com", role=limited_role, company=company)
    token = (await login(api_client, "limited@exemple.com")).json()["access_token"]

    assert (await api_client.get("/api/v1/categories", headers=headers(token))).status_code == 200
    assert (await api_client.get("/api/v1/products", headers=headers(token))).status_code == 403
    assert (
        await api_client.post("/api/v1/products", json={"code": "X", "name": "X"}, headers=headers(token))
    ).status_code == 403
