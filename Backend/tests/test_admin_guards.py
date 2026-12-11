"""Garde-fous d'administration : rôle système indestructible, dernier super-admin protégé."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.users import User
from tests.factories import headers, login, make_company, make_role, make_user

ADMIN_PERMISSIONS = [
    "users:view",
    "users:update",
    "users:delete",
    "roles:view",
    "roles:create",
    "roles:update",
    "roles:delete",
]


async def _admin(api_client, db_session, *, company_code: str = "GUARD"):
    company = await make_company(db_session, company_code)
    role = await make_role(db_session, f"guard_admin_{company_code.lower()}", ADMIN_PERMISSIONS, company.id)
    await make_user(db_session, f"admin-{company_code.lower()}@exemple.com", role=role, company=company)
    token = (await login(api_client, f"admin-{company_code.lower()}@exemple.com")).json()["access_token"]
    return company, role, token


@pytest.mark.asyncio
async def test_system_role_cannot_be_deleted(api_client, db_session):
    _company, _, token = await _admin(api_client, db_session, company_code="SYSROLE")
    system_role = await make_role(db_session, "sys_super", ["users:view"], None, is_system=True)

    response = await api_client.delete(f"/api/v1/roles/{system_role.id}", headers=headers(token))
    assert response.status_code == 400, response.text
    assert "système" in response.json()["detail"]

    active = await api_client.patch(
        f"/api/v1/roles/{system_role.id}", json={"is_active": False}, headers=headers(token)
    )
    assert active.status_code == 400
    assert "désactivé" in active.json()["detail"]


@pytest.mark.asyncio
async def test_last_superuser_cannot_be_deleted_deactivated_or_locked(api_client, db_session):
    company, role, token = await _admin(api_client, db_session, company_code="LASTSUP")
    # Un super-admin réel est toujours affecté à une société (cf. seed) : c'est cet
    # enregistrement `user_roles` qui le rend visible dans le périmètre de la société.
    root = await make_user(db_session, "root-last@exemple.com", role=role, company=company, is_superuser=True)

    deleted = await api_client.delete(f"/api/v1/users/{root.id}", headers=headers(token))
    assert deleted.status_code == 400, deleted.text
    assert "dernier super-administrateur" in deleted.json()["detail"]

    patched = await api_client.patch(f"/api/v1/users/{root.id}", json={"is_active": False}, headers=headers(token))
    assert patched.status_code == 400
    assert "dernier super-administrateur" in patched.json()["detail"]

    locked = await api_client.post(f"/api/v1/users/{root.id}/lock", json={"lock": True}, headers=headers(token))
    assert locked.status_code == 400
    assert "dernier super-administrateur" in locked.json()["detail"]


@pytest.mark.asyncio
async def test_superuser_can_be_removed_when_another_active_one_exists(api_client, db_session):
    company, role, token = await _admin(api_client, db_session, company_code="TWOSUP")
    first = await make_user(db_session, "root-1@exemple.com", role=role, company=company, is_superuser=True)
    await make_user(db_session, "root-2@exemple.com", role=role, company=company, is_superuser=True)

    response = await api_client.delete(f"/api/v1/users/{first.id}", headers=headers(token))
    assert response.status_code == 204, response.text

    remaining = (await db_session.execute(select(User).where(User.email == "root-1@exemple.com"))).scalar_one()
    await db_session.refresh(remaining)
    assert remaining.deleted_at is not None
