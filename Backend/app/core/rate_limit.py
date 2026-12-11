"""Limitation de débit des endpoints sensibles (login), partagée via Redis.

Le compteur est incrémenté par couple **(IP, email)** dans Redis : le quota est
donc commun à tous les workers uvicorn et à toutes les instances de l'API
(contrairement à l'ancienne implémentation en mémoire, qui ne protégeait qu'un
processus).

Fenêtre fixe : `INCR` puis `EXPIRE` à la première frappe. C'est volontairement
simple ; si Redis est injoignable, `LoginRateLimiter` se replie sur un compteur
mémoire (mono-processus) et journalise l'incident : le service reste disponible
mais le quota n'est plus partagé.
"""

from __future__ import annotations

import asyncio
import logging
import time
import weakref
from collections import deque
from typing import Any, Protocol

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import settings

logger = logging.getLogger(__name__)


class RateLimitExceeded(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__(f"Trop de tentatives, réessayez dans {retry_after} s")
        self.retry_after = max(1, int(retry_after))


class RateLimitBackend(Protocol):
    """Compteur à fenêtre fixe (incrément, lecture, remise à zéro)."""

    async def increment(self, key: str) -> int: ...

    async def current(self, key: str) -> tuple[int, int]:
        """Retourne (compteur, secondes restantes avant réinitialisation)."""
        ...

    async def reset(self, key: str) -> None: ...


class RedisRateLimitBackend:
    """Compteur Redis : clé = préfixe + identifiant (IP + email)."""

    def __init__(self, client: Redis, *, prefix: str, window_seconds: int) -> None:
        self.client = client
        self.prefix = prefix
        self.window_seconds = window_seconds

    def _key(self, key: str) -> str:
        return f"{self.prefix}{key}"

    async def increment(self, key: str) -> int:
        redis_key = self._key(key)
        count = int(await self.client.incr(redis_key))
        if count == 1:
            await self.client.expire(redis_key, self.window_seconds)
        return count

    async def current(self, key: str) -> tuple[int, int]:
        redis_key = self._key(key)
        value = await self.client.get(redis_key)
        if value is None:
            return 0, self.window_seconds
        ttl = int(await self.client.ttl(redis_key))
        return int(value), ttl if ttl > 0 else self.window_seconds

    async def reset(self, key: str) -> None:
        await self.client.delete(self._key(key))


class MemoryRateLimitBackend:
    """Repli mono-processus (Redis indisponible, tests unitaires)."""

    def __init__(self, *, window_seconds: int) -> None:
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def _prune(self, key: str, now: float) -> deque[float]:
        bucket = self._hits.setdefault(key, deque())
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        return bucket

    async def increment(self, key: str) -> int:
        bucket = self._prune(key, time.monotonic())
        bucket.append(time.monotonic())
        return len(bucket)

    async def current(self, key: str) -> tuple[int, int]:
        now = time.monotonic()
        bucket = self._prune(key, now)
        if not bucket:
            return 0, self.window_seconds
        return len(bucket), max(1, int(self.window_seconds - (now - bucket[0])))

    async def reset(self, key: str) -> None:
        self._hits.pop(key, None)


class LoginRateLimiter:
    """Façade utilisée par le service d'authentification.

    `check()` avant toute vérification de mot de passe, `hit()` après un échec,
    `reset()` après une connexion réussie.
    """

    def __init__(self, backend: RateLimitBackend, *, fallback: RateLimitBackend, max_attempts: int) -> None:
        self.backend = backend
        self.fallback = fallback
        self.max_attempts = max_attempts

    async def _call(self, method: str, *args: object):
        try:
            return await getattr(self.backend, method)(*args)
        except RedisError as exc:  # pragma: no cover - dépend de l'infra
            logger.warning("Redis indisponible pour le rate limiting, repli mémoire : %s", exc)
            return await getattr(self.fallback, method)(*args)

    async def check(self, key: str) -> None:
        count, retry_after = await self._call("current", key)
        if count >= self.max_attempts:
            raise RateLimitExceeded(retry_after)

    async def hit(self, key: str) -> None:
        await self._call("increment", key)

    async def reset(self, key: str) -> None:
        await self._call("reset", key)


def login_rate_limit_key(ip: str | None, email: str) -> str:
    return f"{ip or 'unknown'}:{email.strip().lower()}"


# Un client Redis et un limiteur par boucle d'événements : une connexion asyncio est
# liée à sa boucle, la réutiliser ailleurs lève « Event loop is closed » (tests,
# workers qui recréent une boucle). Les entrées disparaissent avec la boucle.
_redis_clients: weakref.WeakKeyDictionary[Any, Redis] = weakref.WeakKeyDictionary()
_limiters: weakref.WeakKeyDictionary[Any, LoginRateLimiter] = weakref.WeakKeyDictionary()


def _loop_key() -> Any:
    try:
        return asyncio.get_running_loop()
    except RuntimeError:  # contexte synchrone (scripts, seed)
        return None


def get_redis_client() -> Redis:
    key = _loop_key()
    client = _redis_clients.get(key)
    if client is None:
        client = Redis.from_url(settings.redis_url, encoding="utf-8", decode_responses=True)
        _redis_clients[key] = client
    return client


def get_login_rate_limiter() -> LoginRateLimiter:
    """Quota partagé Redis (un limiteur par boucle), repli mémoire automatique."""
    key = _loop_key()
    limiter = _limiters.get(key)
    if limiter is None:
        limiter = LoginRateLimiter(
            RedisRateLimitBackend(
                get_redis_client(),
                prefix=settings.login_rate_limit_prefix,
                window_seconds=settings.login_rate_limit_window_seconds,
            ),
            fallback=MemoryRateLimitBackend(window_seconds=settings.login_rate_limit_window_seconds),
            max_attempts=settings.login_rate_limit_attempts,
        )
        _limiters[key] = limiter
    return limiter


def reset_login_rate_limiter() -> None:
    """Vide le cache des limiteurs (tests, changement de configuration)."""
    _limiters.clear()
    _redis_clients.clear()
