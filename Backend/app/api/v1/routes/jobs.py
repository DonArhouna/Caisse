"""Suivi et téléchargement des jobs d'arrière-plan (accès limité au demandeur)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import RequestContext, get_current_context
from app.core.database import get_session
from app.services import jobs as jobs_service
from app.services.storage import StorageError, get_storage

router = APIRouter(prefix="/jobs", tags=["jobs"])


class JobOut(BaseModel):
    id: str
    job_type: str
    status: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    expires_at: datetime | None
    error: str | None
    expired: bool
    download_url: str | None


async def _job_or_404(session: AsyncSession, ctx: RequestContext, job_id: str):
    try:
        job = await jobs_service.get_job(session, job_id, ctx)
    except jobs_service.JobError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if job is None:
        # Pas de distinction « existe mais pas à vous » : jamais d'énumération.
        raise HTTPException(status_code=404, detail="Job introuvable")
    return job


@router.get("/{job_id}", response_model=JobOut, summary="Statut d'un job et lien de téléchargement")
async def get_job(
    job_id: str,
    ctx: RequestContext = Depends(get_current_context),
    session: AsyncSession = Depends(get_session),
) -> JobOut:
    job = await _job_or_404(session, ctx, job_id)
    return JobOut(**jobs_service.serialize(job))


@router.get("/{job_id}/download", summary="Télécharger le fichier produit par un job")
async def download_job(
    job_id: str,
    ctx: RequestContext = Depends(get_current_context),
    session: AsyncSession = Depends(get_session),
) -> Response:
    job = await _job_or_404(session, ctx, job_id)
    if job.status != "done" or not job.result_key:
        raise HTTPException(status_code=409, detail=f"Job non terminé (statut : {job.status})")
    if jobs_service.is_expired(job):
        raise HTTPException(status_code=410, detail="Résultat expiré : relancez la génération")

    try:
        content = get_storage().read(job.result_key)
    except StorageError as exc:
        raise HTTPException(status_code=404, detail="Fichier introuvable") from exc

    filename = job.result_key.rsplit("/", 1)[-1]
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
