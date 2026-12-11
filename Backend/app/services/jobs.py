"""Cycle de vie des jobs d'arrière-plan et contrôle d'accès au résultat."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.jobs import BackgroundJob


class JobError(RuntimeError):
    """Job introuvable, expiré ou interdit."""


def _now() -> datetime:
    return datetime.now(UTC)


async def create_job(
    session: AsyncSession,
    *,
    job_type: str,
    owner_user_id: int,
    company_id: int,
    params: dict[str, Any] | None = None,
) -> BackgroundJob:
    job = BackgroundJob(
        job_type=job_type,
        status="queued",
        owner_user_id=owner_user_id,
        company_id=company_id,
        params=json.dumps(params, ensure_ascii=False) if params else None,
    )
    session.add(job)
    await session.flush()
    return job


async def get_job(session: AsyncSession, job_id: str | uuid.UUID, ctx) -> BackgroundJob | None:
    """Job visible par son demandeur uniquement (super-utilisateur : tous)."""
    try:
        identifier = uuid.UUID(str(job_id))
    except (ValueError, AttributeError) as exc:
        raise JobError("Identifiant de job invalide") from exc

    stmt = select(BackgroundJob).where(BackgroundJob.id == identifier)
    if ctx.company_id is not None:
        stmt = stmt.where(BackgroundJob.company_id == ctx.company_id)
    if not ctx.is_superuser:
        stmt = stmt.where(BackgroundJob.owner_user_id == ctx.user.id)
    return (await session.execute(stmt)).scalar_one_or_none()


def is_expired(job: BackgroundJob, *, now: datetime | None = None) -> bool:
    return job.expires_at is not None and job.expires_at <= (now or _now())


async def mark_running(session: AsyncSession, job: BackgroundJob) -> BackgroundJob:
    job.status = "running"
    job.started_at = _now()
    await session.flush()
    return job


async def mark_done(session: AsyncSession, job: BackgroundJob, result_key: str, size: int) -> BackgroundJob:
    now = _now()
    job.status = "done"
    job.result_key = result_key
    job.result_size = size
    job.finished_at = now
    job.expires_at = now + timedelta(hours=settings.jobs_ttl_hours)
    job.error = None
    await session.flush()
    return job


async def mark_failed(session: AsyncSession, job: BackgroundJob, message: str) -> BackgroundJob:
    job.status = "failed"
    job.error = message[:1000]
    job.finished_at = _now()
    await session.flush()
    return job


async def purge_expired(session: AsyncSession, *, now: datetime | None = None) -> int:
    """Supprime les jobs dont le résultat a expiré (à appeler par le worker)."""
    moment = now or _now()
    result = await session.execute(
        delete(BackgroundJob).where(
            BackgroundJob.expires_at.is_not(None),
            BackgroundJob.expires_at < moment,
        )
    )
    await session.flush()
    return int(result.rowcount or 0)


def serialize(job: BackgroundJob) -> dict[str, Any]:
    expired = is_expired(job)
    return {
        "id": str(job.id),
        "job_type": job.job_type,
        "status": job.status,
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "expires_at": job.expires_at,
        "error": job.error,
        "expired": expired,
        # Le lien de téléchargement n'est exposé que si le fichier existe encore.
        "download_url": f"/jobs/{job.id}/download" if job.status == "done" and not expired else None,
    }
