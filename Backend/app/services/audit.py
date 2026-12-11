"""Journal d'audit : actions sensibles (connexions, rôles, contexte, mots de passe…)."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditEntry


async def log_action(
    session: AsyncSession,
    *,
    action: str,
    actor_user_id: int | None = None,
    company_id: int | None = None,
    site_id: int | None = None,
    resource_type: str | None = None,
    resource_id: int | None = None,
    description: str | None = None,
    details: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuditEntry:
    entry = AuditEntry(
        action=action,
        actor_user_id=actor_user_id,
        company_id=company_id,
        site_id=site_id,
        resource_type=resource_type,
        resource_id=resource_id,
        description=description,
        details=details,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.add(entry)
    await session.flush()
    return entry


async def list_audit_entries(
    session: AsyncSession,
    *,
    company_id: int | None,
    limit: int = 100,
) -> list[AuditEntry]:
    from sqlalchemy import select

    stmt = select(AuditEntry).order_by(AuditEntry.created_at.desc()).limit(limit)
    if company_id is not None:
        stmt = stmt.where(AuditEntry.company_id == company_id)
    result = await session.execute(stmt)
    return list(result.scalars().all())


def serialize_details(payload: dict[str, Any]) -> str:
    import json

    return json.dumps(payload, ensure_ascii=False, default=str)
