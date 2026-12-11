"""Point d'entrée du worker arq.

Démarrage (service `worker` de docker-compose) :

    arq app.workers.worker_main.WorkerSettings

Chaque tâche met à jour la ligne `background_jobs` correspondante : le client
suit l'avancement via `GET /jobs/{id}` et télécharge le fichier produit tant
qu'il n'a pas expiré.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, ClassVar

from arq.connections import RedisSettings

from app.core.config import settings
from app.core.database import session_factory
from app.models.jobs import BackgroundJob
from app.services import jobs as jobs_service
from app.services.labels import LabelData, render_labels_pdf
from app.services.storage import get_storage

logger = logging.getLogger(__name__)


async def _run_labels(db, job_id: str, labels: list[dict[str, Any]], sheet: str) -> dict[str, Any]:
    job = await db.get(BackgroundJob, uuid.UUID(job_id))
    if job is None:
        raise RuntimeError(f"Job inconnu : {job_id}")
    await jobs_service.mark_running(db, job)
    await db.commit()
    try:
        pdf = render_labels_pdf([LabelData(**payload) for payload in labels], sheet=sheet)
        key = f"jobs/{job_id}.pdf"
        get_storage().save(key, pdf)
        await jobs_service.mark_done(db, job, key, len(pdf))
        await db.commit()
    except Exception as exc:  # le job doit rester consultable en cas d'échec
        await db.rollback()
        failed = await db.get(BackgroundJob, uuid.UUID(job_id))
        if failed is not None:
            await jobs_service.mark_failed(db, failed, str(exc))
            await db.commit()
        raise
    logger.info("labels_job_done job=%s labels=%s bytes=%s", job_id, len(labels), len(pdf))
    return {"job_id": job_id, "status": "done", "key": key, "labels": len(labels)}


async def generate_labels_job(
    ctx: Any,
    job_id: str,
    labels: list[dict[str, Any]],
    sheet: str,
    session=None,
) -> dict[str, Any]:
    """Génère la planche d'étiquettes et enregistre le PDF (TTL configurable).

    `session` est injectable pour les tests (transaction contrôlée) ; en
    production arq n'appelle que `(ctx, job_id, labels, sheet)`.
    """
    if session is not None:
        return await _run_labels(session, job_id, labels, sheet)
    async with session_factory()() as db:
        return await _run_labels(db, job_id, labels, sheet)


class WorkerSettings:
    """Configuration arq (fonctions exposées, file Redis, timeouts)."""

    functions: ClassVar[list] = [generate_labels_job]
    redis_settings: ClassVar[RedisSettings] = RedisSettings.from_dsn(settings.arq_redis_url)
    max_jobs = 4
    job_timeout = 600
    keep_result = 3600
