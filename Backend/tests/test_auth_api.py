"""Tests d'authentification, permissions et filtrage société/site (API + vraie base)."""

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.security import hash_password
from app.models.auth import LoginHistory
from app.models.organization import Company, Currency
from app.models.users import Permission, Role, RolePermission, User, UserRole
from app.services.permissions import sync_permissions

PASSWORD = "MotDePasse@2026!"


async def _currency(db_session) -> Currency:
    currency = (await db_session.execute(select(Currency).where(Currency.code == "XOF"))).scalar_one_or_none()
    if currency is None:
        currency = Currency(code="XOF", name="Franc CFA", symbol="FCFA", decimals=0)
        db_session.add(currency)
        await db_session.flush()
    return currency


async def _company(db_session, code: str) -> Company:
    await _currency(db_session)
    company = Company(code=code, name=f"Société {code}", currency_code="XOF")
    db_session.add(company)
    await db_session.flush()
    return company


async def _role(db_session, code: str, permissions: list[str], company_id: int | None = None) -> Role:
    await sync_permissions(db_session)
    role = Role(code=code, name=code.title(), company_id=company_id, is_system=False)
    db_session.add(role)
    await db_session.flush()
    for permission_code in permissions:
        permission = (
            await db_session.execute(select(Permission).where(Permission.code == permission_code))
        ).scalar_one()
        db_session.add(RolePermission(role_id=role.id, permission_id=permission.id))
    await db_session.flush()
    return role


async def _user(
    db_session,
    email: str,
    *,
    role: Role | None = None,
    company: Company | None = None,
    is_superuser: bool = False,
    password: str = PASSWORD,
) -> User:
    user = User(
        email=email,
        full_name=email,
        hashed_password=hash_password(password),
        is_active=True,
        is_superuser=is_superuser,
    )
    db_session.add(user)
    await db_session.flush()
    if role is not None:
        db_session.add(
            UserRole(
                user_id=user.id,
                role_id=role.id,
                company_id=company.id if company else None,
                is_active=True,
            )
        )
        await db_session.flush()
    return user


async def _login(api_client, email: str, password: str = PASSWORD):
    return await api_client.post("/api/v1/auth/login", json={"email": email, "password": password})


@pytest.mark.asyncio
async def test_login_and_me(api_client, db_session):
    company = await _company(db_session, "SOC-LOGIN")
    role = await _role(db_session, "reader", ["users:view"], company.id)
    await _user(db_session, "login@exemple.com", role=role, company=company)

    response = await _login(api_client, "login@exemple.com")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["access_token"]
    assert payload["user"]["email"] == "login@exemple.com"
    assert payload["context"]["company_id"] == company.id
    assert "users:view" in payload["permissions"]

    me = await api_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {payload['access_token']}"})
    assert me.status_code == 200, me.text
    assert me.json()["user"]["email"] == "login@exemple.com"
    assert me.json()["contexts"][0]["company_code"] == "SOC-LOGIN"


@pytest.mark.asyncio
async def test_login_wrong_password_records_history(api_client, db_session):
    await _user(db_session, "fail@exemple.com")
    response = await _login(api_client, "fail@exemple.com", "MauvaisMotDePasse!")
    assert response.status_code == 401
    rows = (
        (await db_session.execute(select(LoginHistory).where(LoginHistory.email == "fail@exemple.com"))).scalars().all()
    )
    assert len(rows) == 1
    assert rows[0].success is False
    assert rows[0].failure_reason == "bad_password"


@pytest.mark.asyncio
async def test_lockout_after_max_attempts(api_client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "max_failed_login_attempts", 3)
    await _user(db_session, "lock@exemple.com")

    statuses = []
    for _ in range(3):
        statuses.append((await _login(api_client, "lock@exemple.com", "Mauvais!")).status_code)
    assert statuses == [401, 401, 423]

    # Même avec le bon mot de passe, le compte reste verrouillé.
    locked = await _login(api_client, "lock@exemple.com")
    assert locked.status_code == 423

    user = (await db_session.execute(select(User).where(User.email == "lock@exemple.com"))).scalar_one()
    await db_session.refresh(user)
    assert user.is_locked is True
    assert user.locked_until is not None


@pytest.mark.asyncio
async def test_refresh_token_is_http_only_cookie_and_rotates(api_client, db_session):
    company = await _company(db_session, "SOC-REF")
    role = await _role(db_session, "reader2", ["users:view"], company.id)
    await _user(db_session, "refresh@exemple.com", role=role, company=company)

    login = await _login(api_client, "refresh@exemple.com")
    payload = login.json()
    # Le refresh token n'est jamais dans le corps de la réponse.
    assert "refresh_token" not in payload
    set_cookie = login.headers["set-cookie"]
    assert "HttpOnly" in set_cookie
    assert "Path=/api/v1/auth" in set_cookie
    first_refresh = api_client.cookies.get("caisse_refresh")
    assert first_refresh

    rotated = await api_client.post("/api/v1/auth/refresh")
    assert rotated.status_code == 200, rotated.text
    assert "refresh_token" not in rotated.json()
    second_refresh = api_client.cookies.get("caisse_refresh")
    assert second_refresh and second_refresh != first_refresh

    # Réutilisation de l'ancien cookie (corps accepté hors navigateur) : refusée.
    api_client.cookies.delete("caisse_refresh")
    reuse = await api_client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert reuse.status_code == 401

    # Le jeton issu de la rotation a été révoqué avec sa famille.
    after = await api_client.post("/api/v1/auth/refresh", json={"refresh_token": second_refresh})
    assert after.status_code == 401


@pytest.mark.asyncio
async def test_logout_clears_refresh_cookie(api_client, db_session):
    company = await _company(db_session, "SOC-LOGOUT")
    role = await _role(db_session, "reader_logout", ["users:view"], company.id)
    await _user(db_session, "logout@exemple.com", role=role, company=company)

    login = await _login(api_client, "logout@exemple.com")
    token = login.json()["access_token"]
    refresh = api_client.cookies.get("caisse_refresh")
    assert refresh

    response = await api_client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200, response.text
    assert api_client.cookies.get("caisse_refresh") in (None, "")

    rejected = await api_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert rejected.status_code == 401


@pytest.mark.asyncio
async def test_permission_denied_then_granted(api_client, db_session):
    company = await _company(db_session, "SOC-PERM")
    narrow = await _role(db_session, "no_user_access", ["products:view"], company.id)
    await _user(db_session, "narrow@exemple.com", role=narrow, company=company)

    login = await _login(api_client, "narrow@exemple.com")
    token = login.json()["access_token"]
    denied = await api_client.get("/api/v1/users", headers={"Authorization": f"Bearer {token}"})
    assert denied.status_code == 403

    wide = await _role(db_session, "user_reader", ["users:view"], company.id)
    user = (await db_session.execute(select(User).where(User.email == "narrow@exemple.com"))).scalar_one()
    await db_session.refresh(user)
    db_session.add(UserRole(user_id=user.id, role_id=wide.id, company_id=company.id))
    await db_session.flush()

    granted = await api_client.get("/api/v1/users", headers={"Authorization": f"Bearer {token}"})
    assert granted.status_code == 200, granted.text
    assert granted.json()["total"] == 1


@pytest.mark.asyncio
async def test_tenant_filtering_by_company(api_client, db_session):
    company_a = await _company(db_session, "SOC-A")
    company_b = await _company(db_session, "SOC-B")
    role = await _role(db_session, "company_reader", ["companies:view"], company_a.id)
    await _user(db_session, "tenant@exemple.com", role=role, company=company_a)

    login = await _login(api_client, "tenant@exemple.com")
    payload = login.json()
    assert len(payload["contexts"]) == 1
    assert payload["contexts"][0]["company_id"] == company_a.id

    companies = await api_client.get(
        "/api/v1/companies", headers={"Authorization": f"Bearer {payload['access_token']}"}
    )
    assert companies.status_code == 200, companies.text
    ids = {c["id"] for c in companies.json()}
    assert ids == {company_a.id}
    assert company_b.id not in ids


@pytest.mark.asyncio
async def test_change_context_rejects_foreign_company(api_client, db_session):
    company_a = await _company(db_session, "SOC-CTX-A")
    company_b = await _company(db_session, "SOC-CTX-B")
    role = await _role(db_session, "reader3", ["users:view"], company_a.id)
    await _user(db_session, "ctx@exemple.com", role=role, company=company_a)

    login = await _login(api_client, "ctx@exemple.com")
    token = login.json()["access_token"]
    denied = await api_client.post(
        "/api/v1/auth/context",
        json={"company_id": company_b.id, "site_id": None},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert denied.status_code == 403

    granted = await api_client.post(
        "/api/v1/auth/context",
        json={"company_id": company_a.id, "site_id": None},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert granted.status_code == 200, granted.text
    assert granted.json()["access_token"]


@pytest.mark.asyncio
async def test_roles_matrix_and_crud(api_client, db_session):
    company = await _company(db_session, "SOC-ROLES")
    admin_role = await _role(db_session, "role_admin", ["roles:view", "roles:create", "roles:update"], company.id)
    await _user(db_session, "roles@exemple.com", role=admin_role, company=company)

    login = await _login(api_client, "roles@exemple.com")
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    created = await api_client.post(
        "/api/v1/roles",
        json={
            "code": "auditor",
            "name": "Auditeur",
            "company_id": company.id,
            "permissions": ["reports:view", "audit:view"],
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    role_id = created.json()["id"]
    assert set(created.json()["permissions"]) == {"reports:view", "audit:view"}

    matrix = await api_client.get("/api/v1/roles/matrix", headers=headers)
    assert matrix.status_code == 200, matrix.text
    payload = matrix.json()
    assert role_id in {role["id"] for role in payload["roles"]}
    row = next(r for r in payload["matrix"] if r["permission"] == "audit:view")
    assert row["roles"][str(role_id)] is True

    updated = await api_client.put(
        f"/api/v1/roles/{role_id}/permissions",
        json={"permissions": ["reports:view"]},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["permissions"] == ["reports:view"]


@pytest.mark.asyncio
async def test_superuser_sees_everything(api_client, db_session):
    await _company(db_session, "SOC-SUP-A")
    await _company(db_session, "SOC-SUP-B")
    await _user(db_session, "root@exemple.com", is_superuser=True)

    login = await _login(api_client, "root@exemple.com")
    payload = login.json()
    assert payload["context"]["company_id"] is None
    assert "roles:create" in payload["permissions"]

    companies = await api_client.get(
        "/api/v1/companies", headers={"Authorization": f"Bearer {payload['access_token']}"}
    )
    assert companies.status_code == 200
    assert len(companies.json()) >= 2
