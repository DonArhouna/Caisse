"""Jobs arq : planche > seuil, suivi du statut, téléchargement, expiration, propriétaire."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import select

from app.models.jobs import BackgroundJob
from app.models.product import Product
from app.workers.worker_main import generate_labels_job
from tests.factories import headers, login, make_company, make_role, make_user

PERMISSIONS = ["products:view", "products:export", "products:create", "products:update"]
LABEL_COUNT = 210


async def _setup(api_client, db_session):
    company = await make_company(db_session, "JOB-A")
    role = await make_role(db_session, "job_admin", PERMISSIONS, company.id)
    await make_user(db_session, "job-a@exemple.com", role=role, company=company)
    await make_user(db_session, "job-b@exemple.com", role=role, company=company)

    products = []
    for index in range(3):
        product = Product(
            code=f"JOB-{index}",
            name=f"Article job {index}",
            company_id=company.id,
            sale_price=Decimal("1500"),
        )
        db_session.add(product)
        products.append(product)
    await db_session.flush()

    response = await login(api_client, "job-a@exemple.com")
    assert response.status_code == 200, response.text
    other = await login(api_client, "job-b@exemple.com")
    assert other.status_code == 200, other.text
    return company, products, response.json()["access_token"], other.json()["access_token"]


def label_payload(count: int) -> list[dict[str, str]]:
    return [
        {"name": "Article étiquette", "price_text": "1 500 FCFA", "barcode": "2000000000015", "sku": "JOB-0"}
        for _ in range(count)
    ]


@pytest.mark.asyncio
async def test_large_batch_is_queued_then_downloadable(api_client, db_session):
    _, products, token, _ = await _setup(api_client, db_session)
    payload = {
        "items": [{"product_id": product.id, "quantity": 70} for product in products],
        "sheet_format": "a4_3x8",
    }

    response = await api_client.post("/api/v1/products/labels.pdf", json=payload, headers=headers(token))
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["mode"] == "async"
    assert body["labels"] == LABEL_COUNT  # 3 x 70 : au-delà du seuil de 200
    job_id = body["job_id"]

    queued = await api_client.get(f"/api/v1/jobs/{job_id}", headers=headers(token))
    assert queued.status_code == 200, queued.text
    assert queued.json()["status"] == "queued"
    assert queued.json()["download_url"] is None

    # Exécution de la tâche arq (en production, le service `worker` la consomme).
    result = await generate_labels_job(None, job_id, label_payload(LABEL_COUNT), "a4_3x8", db_session)
    assert result["status"] == "done"
    assert result["labels"] == LABEL_COUNT

    done = await api_client.get(f"/api/v1/jobs/{job_id}", headers=headers(token))
    data = done.json()
    assert data["status"] == "done"
    assert data["download_url"] == f"/jobs/{job_id}/download"
    assert data["expires_at"] is not None
    assert data["error"] is None

    pdf = await api_client.get(f"/api/v1/jobs/{job_id}/download", headers=headers(token))
    assert pdf.status_code == 200, pdf.text
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["cache-control"] == "private, no-store"
    assert pdf.content.startswith(b"%PDF")
    assert len(pdf.content) > 10_000


@pytest.mark.asyncio
async def test_job_is_only_visible_to_its_owner(api_client, db_session):
    _, products, token, other_token = await _setup(api_client, db_session)
    payload = {"items": [{"product_id": products[0].id, "quantity": 201}], "sheet_format": "a4_3x8"}
    response = await api_client.post("/api/v1/products/labels.pdf", json=payload, headers=headers(token))
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]

    # Même société, autre utilisateur : introuvable (pas de fuite d'existence).
    foreign = await api_client.get(f"/api/v1/jobs/{job_id}", headers=headers(other_token))
    assert foreign.status_code == 404
    foreign_download = await api_client.get(f"/api/v1/jobs/{job_id}/download", headers=headers(other_token))
    assert foreign_download.status_code == 404

    anonymous = await api_client.get(f"/api/v1/jobs/{job_id}")
    assert anonymous.status_code == 401


@pytest.mark.asyncio
async def test_expired_result_is_not_downloadable(api_client, db_session):
    _, products, token, _ = await _setup(api_client, db_session)
    payload = {"items": [{"product_id": products[0].id, "quantity": 205}], "sheet_format": "a4_3x8"}
    response = await api_client.post("/api/v1/products/labels.pdf", json=payload, headers=headers(token))
    job_id = response.json()["job_id"]

    await generate_labels_job(None, job_id, label_payload(205), "a4_3x8", db_session)
    job = (await db_session.execute(select(BackgroundJob))).scalars().first()
    job.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db_session.flush()

    status = await api_client.get(f"/api/v1/jobs/{job_id}", headers=headers(token))
    assert status.json()["expired"] is True
    assert status.json()["download_url"] is None

    download = await api_client.get(f"/api/v1/jobs/{job_id}/download", headers=headers(token))
    assert download.status_code == 410


@pytest.mark.asyncio
async def test_download_before_completion_is_rejected(api_client, db_session):
    _, products, token, _ = await _setup(api_client, db_session)
    payload = {"items": [{"product_id": products[0].id, "quantity": 260}], "sheet_format": "a4_3x8"}
    response = await api_client.post("/api/v1/products/labels.pdf", json=payload, headers=headers(token))
    job_id = response.json()["job_id"]

    download = await api_client.get(f"/api/v1/jobs/{job_id}/download", headers=headers(token))
    assert download.status_code == 409


@pytest.mark.asyncio
async def test_small_batch_stays_synchronous(api_client, db_session):
    _, products, token, _ = await _setup(api_client, db_session)
    payload = {"items": [{"product_id": products[0].id, "quantity": 2}], "sheet_format": "a4_3x8"}
    response = await api_client.post("/api/v1/products/labels.pdf", json=payload, headers=headers(token))
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")


def test_png_helper_is_valid() -> None:
    """Garde-fou : l'image utilisée par les tests d'isolation est bien un PNG."""
    buffer = BytesIO()
    Image.new("RGB", (64, 64), (255, 0, 0)).save(buffer, format="PNG")
    assert buffer.getvalue().startswith(b"\x89PNG")
