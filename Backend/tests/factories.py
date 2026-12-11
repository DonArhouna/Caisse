"""Fabriques de test : société, rôle, utilisateur, connexion."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.organization import Company, Currency, Site
from app.models.users import Permission, Role, RolePermission, User, UserRole
from app.services.permissions import sync_permissions

PASSWORD = "MotDePasse@2026!"


async def ensure_currency(session: AsyncSession, code: str = "XOF", decimals: int = 0) -> Currency:
    currency = (await session.execute(select(Currency).where(Currency.code == code))).scalar_one_or_none()
    if currency is None:
        currency = Currency(
            code=code,
            name=f"Devise {code}",
            symbol=code,
            decimals=decimals,
            thousands_sep=" ",
            decimal_sep=",",
        )
        session.add(currency)
        await session.flush()
    return currency


async def make_company(
    session: AsyncSession,
    code: str = "SOC-TEST",
    *,
    currency: str = "XOF",
    decimals: int = 0,
    barcode_prefix: str = "20",
) -> Company:
    await ensure_currency(session, currency, decimals)
    company = Company(
        code=code,
        name=f"Société {code}",
        currency_code=currency,
        barcode_prefix=barcode_prefix,
    )
    session.add(company)
    await session.flush()
    return company


async def make_site(session: AsyncSession, company: Company, code: str = "S1") -> Site:
    site = Site(code=code, name=f"Site {code}", company_id=company.id)
    session.add(site)
    await session.flush()
    return site


async def make_role(
    session: AsyncSession,
    code: str,
    permissions: list[str],
    company_id: int | None = None,
    *,
    is_system: bool = False,
) -> Role:
    await sync_permissions(session)
    role = Role(code=code, name=code.title(), company_id=company_id, is_system=is_system)
    session.add(role)
    await session.flush()
    for permission_code in permissions:
        permission = (await session.execute(select(Permission).where(Permission.code == permission_code))).scalar_one()
        session.add(RolePermission(role_id=role.id, permission_id=permission.id))
    await session.flush()
    return role


async def make_user(
    session: AsyncSession,
    email: str,
    *,
    role: Role | None = None,
    company: Company | None = None,
    site: Site | None = None,
    is_superuser: bool = False,
    password: str = PASSWORD,
    is_active: bool = True,
) -> User:
    user = User(
        email=email,
        full_name=email,
        hashed_password=hash_password(password),
        is_active=is_active,
        is_superuser=is_superuser,
    )
    session.add(user)
    await session.flush()
    if role is not None:
        session.add(
            UserRole(
                user_id=user.id,
                role_id=role.id,
                company_id=company.id if company else None,
                site_id=site.id if site else None,
                is_active=True,
            )
        )
        await session.flush()
    return user


async def login(api_client, email: str, password: str = PASSWORD):
    return await api_client.post("/api/v1/auth/login", json={"email": email, "password": password})


async def login_token(api_client, email: str, password: str = PASSWORD) -> str:
    response = await login(api_client, email, password)
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
