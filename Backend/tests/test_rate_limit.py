"""Rate limiting du login : backend Redis, repli mémoire, quota partagé côté API."""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.core.rate_limit import (
    LoginRateLimiter,
    MemoryRateLimitBackend,
    RateLimitExceeded,
    RedisRateLimitBackend,
    login_rate_limit_key,
    reset_login_rate_limiter,
)
from tests.factories import login, make_company, make_role, make_user


class FakeRedis:
    """Client Redis minimal : suffisant pour tester la fenêtre fixe."""

    def __init__(self) -> None:
        self.values: dict[str, int] = {}
        self.ttls: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self.values[key] = self.values.get(key, 0) + 1
        return self.values[key]

    async def expire(self, key: str, seconds: int) -> bool:
        self.ttls[key] = seconds
        return True

    async def get(self, key: str):
        value = self.values.get(key)
        return None if value is None else str(value)

    async def ttl(self, key: str) -> int:
        return self.ttls.get(key, -2)

    async def delete(self, key: str) -> int:
        self.values.pop(key, None)
        self.ttls.pop(key, None)
        return 1


def test_login_key_is_ip_and_email() -> None:
    assert login_rate_limit_key("10.0.0.1", "  Jane@Exemple.COM ") == "10.0.0.1:jane@exemple.com"
    assert login_rate_limit_key(None, "a@b.c") == "unknown:a@b.c"


@pytest.mark.asyncio
async def test_redis_backend_counts_and_expires() -> None:
    client = FakeRedis()
    backend = RedisRateLimitBackend(client, prefix="rate:login:", window_seconds=60)
    assert await backend.increment("ip:mail") == 1
    assert client.ttls["rate:login:ip:mail"] == 60
    await backend.increment("ip:mail")
    assert await backend.current("ip:mail") == (2, 60)
    await backend.reset("ip:mail")
    assert await backend.current("ip:mail") == (0, 60)


@pytest.mark.asyncio
async def test_limiter_shared_across_two_facades_on_same_redis() -> None:
    """Deux instances API (deux façades) partagent le même compteur Redis."""
    client = FakeRedis()
    window = {"window_seconds": 60}
    first = LoginRateLimiter(
        RedisRateLimitBackend(client, prefix="rate:login:", **window),
        fallback=MemoryRateLimitBackend(**window),
        max_attempts=2,
    )
    second = LoginRateLimiter(
        RedisRateLimitBackend(client, prefix="rate:login:", **window),
        fallback=MemoryRateLimitBackend(**window),
        max_attempts=2,
    )
    await first.hit("1.2.3.4:a@b.c")
    await first.hit("1.2.3.4:a@b.c")
    with pytest.raises(RateLimitExceeded) as excinfo:
        await second.check("1.2.3.4:a@b.c")
    assert excinfo.value.retry_after >= 1


@pytest.mark.asyncio
async def test_memory_fallback_still_limits() -> None:
    limiter = LoginRateLimiter(
        MemoryRateLimitBackend(window_seconds=60),
        fallback=MemoryRateLimitBackend(window_seconds=60),
        max_attempts=1,
    )
    await limiter.hit("k")
    with pytest.raises(RateLimitExceeded):
        await limiter.check("k")
    await limiter.reset("k")
    await limiter.check("k")  # ne lève plus


@pytest.mark.asyncio
async def test_login_returns_429_when_quota_exceeded(api_client, db_session, monkeypatch) -> None:
    """Le quota est appliqué par l'API (Redis en test, base réelle)."""
    monkeypatch.setattr(settings, "login_rate_limit_attempts", 2)
    reset_login_rate_limiter()
    company = await make_company(db_session, "SOC-RATE")
    role = await make_role(db_session, "rate_reader", ["users:view"], company.id)
    await make_user(db_session, "rate@exemple.com", role=role, company=company)

    # Email inconnu : pas de hachage Argon2, donc test rapide.
    statuses = []
    for _ in range(3):
        response = await login(api_client, "inconnu@exemple.com", "Mauvais!")
        statuses.append(response.status_code)
    assert statuses == [401, 401, 429]
    assert "Réessayez" in (await login(api_client, "inconnu@exemple.com", "Mauvais!")).json()["detail"]

    reset_login_rate_limiter()
