import asyncio
import logging
from typing import Any

from arq import worker
from arq.connections import ArqRedis

from app.core.config import settings
from app.workers.tasks import Worker


async def create_pool() -> ArqRedis:
    from redis.asyncio import Redis

    return Redis.from_url(settings.arq_redis_url, encoding="utf-8", decode_responses=True)


async def close_pool(pool: ArqRedis) -> None:
    await pool.aclose()


async def cron_jobs(ctx: dict[str, Any]) -> None:
    """Tâches périodiques ARQ ; à compléter une fois les connecteurs fonctionnels."""
    pass


class AppContext:
    redis: ArqRedis

    def __init__(self, redis: ArqRedis):
        self.redis = redis

    @property
    def worker(self) -> Worker:
        return Worker(redis=self.redis)


async def main() -> None:
    """Point d'entrée ARQ : démarche le worker avec le contexte et les tâches planifiées."""
    pool: ArqRedis = await create_pool()
    ctx = AppContext(pool)
    await worker(
        functions=[
            ctx.worker.healthcheck,
            ctx.worker.sync_sage_job,
            ctx.worker.generate_pdf_batch,
            ctx.worker.generate_labels_job,
            ctx.worker.send_email,
        ],
        cron_functions=[cron_jobs],
        redis=pool,
        max_jobs=10,
        job_timeout=300,
        dq_timeout=300,
        max_tries=3,
        retry_delays=[10, 60, 300],
        logging_=logging.getLogger("arq.worker"),
    )


if __name__ == "__main__":
    asyncio.run(main())
