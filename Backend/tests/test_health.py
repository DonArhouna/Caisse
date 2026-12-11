"""Tests de validation de l'environnement."""

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    """Client de test FastAPI."""
    return TestClient(app)


def test_health_endpoint_returns_ok(client):
    """GET /health doit retourner 200 avec status=ok."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_ready_endpoint_returns_ready(client):
    """GET /health/ready doit retourner 200 avec status=ready."""
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
