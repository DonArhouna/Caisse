"""Seed idempotent : permissions, rôles par défaut, packs de configuration, super-admin.

Utilisation :
    python -m scripts.seed
    SEED_PACKS=xof_tva18,eur SEED_COMPANY_CODE=MA-SOC \
    SUPERADMIN_EMAIL=admin@exemple.com SUPERADMIN_PASSWORD=... python -m scripts.seed

Aucune donnée métier n'est codée en dur dans les services : tout passe par les
packs (`app/core/config_packs.py`) et les variables d'environnement.
"""

import asyncio
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.config_packs import CONFIG_PACKS
from app.core.permissions import DEFAULT_ROLES, expand_permissions
from app.core.security import hash_password
from app.models.organization import Company, Currency, LegalizationCountry
from app.models.taxes import TaxCode, TaxRegime
from app.models.users import Role, User, UserRole
from app.services.customers import ensure_passage_customer
from app.services.permissions import sync_permissions


async def seed_permissions(session) -> dict[str, int]:
    return await sync_permissions(session)


async def seed_roles(session) -> list[Role]:
    roles: list[Role] = []
    for code, definition in DEFAULT_ROLES.items():
        role = (
            await session.execute(
                select(Role).where(Role.code == code, Role.company_id.is_(None), Role.deleted_at.is_(None))
            )
        ).scalar_one_or_none()
        if role is None:
            role = Role(
                code=code,
                name=str(definition["name"]),
                description="Rôle système",
                company_id=None,
                is_system=True,
                is_active=True,
            )
            session.add(role)
            await session.flush()
        patterns = definition["permissions"]
        codes = list(expand_permissions(["*"] if patterns == "*" else list(patterns)))
        from app.services.roles import set_permissions

        await set_permissions(session, role, codes)
        roles.append(role)
    return roles


async def seed_reference_data(session, packs: list[str]) -> None:
    """Devises et pays (référentiel global) pour chaque pack activé."""
    for pack_code in dict.fromkeys(packs):
        pack = CONFIG_PACKS.get(pack_code)
        if pack is None:
            raise SystemExit(f"Pack de configuration inconnu : {pack_code}")
        currency = pack["currency"]
        exists = (await session.execute(select(Currency).where(Currency.code == currency["code"]))).scalar_one_or_none()
        if exists is None:
            session.add(Currency(**currency))
        country = pack["country"]
        exists_country = (
            await session.execute(select(LegalizationCountry).where(LegalizationCountry.code == country["code"]))
        ).scalar_one_or_none()
        if exists_country is None:
            session.add(
                LegalizationCountry(
                    code=country["code"],
                    name=country["name"],
                    currency_code=country["currency_code"],
                )
            )
        await session.flush()


async def seed_company(session, pack_code: str) -> Company | None:
    """Société de démonstration + taxes du pack principal, idempotent."""
    pack = CONFIG_PACKS.get(pack_code)
    if pack is None:
        raise SystemExit(f"Pack de configuration inconnu : {pack_code}")
    company = (
        await session.execute(select(Company).where(Company.code == settings.seed_company_code))
    ).scalar_one_or_none()
    if company is None:
        company = Company(
            code=settings.seed_company_code,
            name=settings.seed_company_name,
            currency_code=pack["currency"]["code"],
            country_code=pack["country"]["code"],
        )
        session.add(company)
        await session.flush()

    regime_definition = pack["regime"]
    regime = (
        await session.execute(
            select(TaxRegime).where(
                TaxRegime.company_id == company.id,
                TaxRegime.code == regime_definition["code"],
                TaxRegime.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if regime is None:
        regime = TaxRegime(
            company_id=company.id,
            code=regime_definition["code"],
            name=regime_definition["name"],
            description=regime_definition.get("description"),
            default_tax_codes=",".join(regime_definition.get("default_tax_codes", [])),
        )
        session.add(regime)
        await session.flush()
    if company.tax_regime_id is None:
        company.tax_regime_id = regime.id

    for tax in pack["taxes"]:
        existing = (
            await session.execute(
                select(TaxCode).where(
                    TaxCode.company_id == company.id,
                    TaxCode.code == tax["code"],
                    TaxCode.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                TaxCode(
                    company_id=company.id,
                    code=tax["code"],
                    name=tax["name"],
                    rate=tax["rate"],
                    type=tax["type"],
                    is_recoverable=tax["is_recoverable"],
                )
            )
    await session.flush()
    return company


async def seed_superadmin(session, company: Company | None) -> User | None:
    if not settings.superadmin_email or not settings.superadmin_password:
        print("⚠️  SUPERADMIN_EMAIL / SUPERADMIN_PASSWORD absents : super-admin non créé.")
        return None
    email = settings.superadmin_email.lower()
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None:
        user = User(
            email=email,
            full_name=settings.superadmin_full_name,
            hashed_password=hash_password(settings.superadmin_password),
            is_active=True,
            is_superuser=True,
            must_change_password=True,
        )
        session.add(user)
        await session.flush()
    else:
        user.is_superuser = True
        user.is_active = True

    super_admin_role = (
        await session.execute(select(Role).where(Role.code == "super_admin", Role.company_id.is_(None)))
    ).scalar_one_or_none()
    if super_admin_role is not None:
        assignment = (
            await session.execute(
                select(UserRole).where(UserRole.user_id == user.id, UserRole.role_id == super_admin_role.id)
            )
        ).scalar_one_or_none()
        if assignment is None:
            session.add(
                UserRole(
                    user_id=user.id,
                    role_id=super_admin_role.id,
                    company_id=company.id if company else None,
                    is_active=True,
                )
            )
    await session.flush()
    return user


async def main() -> int:
    packs = settings.seed_packs_list
    # Le seed écrit des rôles/permissions : rôle propriétaire, pas `casse_app`.
    engine = create_async_engine(settings.migration_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            stats = await seed_permissions(session)
            roles = await seed_roles(session)
            await seed_reference_data(session, packs)
            company = await seed_company(session, packs[0]) if packs else None
            if company is not None:
                # Client générique protégé : créé pour chaque société.
                await ensure_passage_customer(session, company.id)
            admin = await seed_superadmin(session, company)
            await session.commit()
    finally:
        await engine.dispose()

    print("✅ Seed terminé")
    print(f"   permissions : {stats}")
    print(f"   rôles       : {', '.join(r.code for r in roles)}")
    print(f"   packs       : {', '.join(packs) or '(aucun)'}")
    print(f"   société     : {company.code if company else '(aucune)'}")
    print(f"   super-admin : {admin.email if admin else '(non créé)'}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
