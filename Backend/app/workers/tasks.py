import json
import logging
from typing import Any

from redis.asyncio import Redis

from app.core.config import settings

logger = logging.getLogger(__name__)

# ---------- configuration ARQ ----------

# Fonctions périodiques (crontab ARQ) — à activer pour les jobs récurrents.
scheduled_tasks = [
    # Exemple : sync Sage toutes les 6h (à activer une fois connecteur fonctionnel).
    # cron("sync_sage_incremental", hour={0, 6, 12, 18}, timeout=300),
]


async def create_redis_pool() -> Redis:
    return Redis.from_url(settings.redis_url, encoding="utf-8", decode_responses=True)


async def close_redis_pool(pool: Redis) -> None:
    await pool.aclose()


class Worker:
    """Classe de tâches ARQ. Chaque méthode async est une tâche exposée à l'ordonnanceur."""

    redis: Redis

    def __init__(self, redis: Redis):
        self.redis = redis

    async def healthcheck(self) -> dict[str, Any]:
        """Tâche de healthcheck simple (utilisée par les monitors)."""
        return {"status": "ok", "timestamp": json.dumps(None)}  # placeholder ; à préciser

    async def sync_sage_job(self, job_id: int, payload: dict[str, Any], max_attempts: int = 3) -> dict[str, Any]:
        """Exécute une tâche de synchronisation Sage idempotente.

        Place holder : à implémenter avec les connecteurs dans la phase 7.
        """
        logger.info("sage_sync_job", extra={"job_id": job_id, "payload": payload})
        # TODO : appeler le connecteur approprié, écrire le résultat dans `sage_sync_jobs`.
        return {"job_id": job_id, "status": "success", "note": "placeholder"}

    async def generate_pdf_batch(self, report_type: str, company_id: int, site_id: int | None) -> dict[str, Any]:
        """Génère un lot de rapports PDF (Z, récapitulatif, étiquettes) — placeholder."""
        logger.info("pdf_batch", extra={"report_type": report_type, "company_id": company_id, "site_id": site_id})
        # TODO : WeasyPrint/ReportLab batch avec jobs internes.
        return {"report_type": report_type, "status": "success", "note": "placeholder"}

    # La génération d'étiquettes vit dans `app.workers.worker_main` : la tâche y
    # met à jour `background_jobs` (statut + fichier téléchargeable avec TTL).

    async def send_email(self, to: str, subject: str, body: str, company_id: int) -> dict[str, Any]:
        """Envoi de courriel (placeholder ; à brancher avec un transporteur dans une future phase)."""
        logger.info("email", extra={"to": to, "subject": subject, "company_id": company_id})
        # TODO : utiliser un backend (SMTP, API tiers).
        return {"to": to, "status": "queued", "note": "placeholder"}


# ---------- point d'entrée ARQ pour les workers ----------

# Le worker ARQ sera démarré avec : arq /app/app/workers/workers.py $REDIS_URL
# voir app/worker_main.py pour la configuration.
