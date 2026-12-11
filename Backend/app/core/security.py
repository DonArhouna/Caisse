"""Primitives de sécurité : hachage Argon2, JWT d'accès, jetons opaques hachés."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerifyMismatchError
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from pydantic import ValidationError

from app.core.config import settings

ALGORITHM = "HS256"

ACCESS_TOKEN_EXPIRE: timedelta = timedelta(minutes=settings.access_token_expire_minutes)
REFRESH_TOKEN_EXPIRE: timedelta = timedelta(days=settings.refresh_token_expire_days)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.api_prefix}/auth/login", auto_error=False)

pwd_hasher = PasswordHasher(
    time_cost=settings.argon2_time_cost,
    memory_cost=settings.argon2_memory_cost,
    parallelism=settings.argon2_parallelism,
    hash_len=settings.argon2_hash_len,
    salt_len=settings.argon2_salt_len,
    type=Type.ID,
)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Vérifie un mot de passe brut contre un hash argon2 (jamais d'exception)."""
    try:
        pwd_hasher.verify(hashed_password, plain_password)
        return True
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def hash_password(password: str) -> str:
    return pwd_hasher.hash(password)


def password_needs_rehash(hashed_password: str) -> bool:
    try:
        return pwd_hasher.check_needs_rehash(hashed_password)
    except Exception:
        return True


# ── JWT d'accès ─────────────────────────────────────────────────────────────


def create_access_token(
    subject: Any,
    expires_delta: timedelta | None = None,
    extra_claims: dict[str, Any] | None = None,
    company_id: int | None = None,
    site_id: int | None = None,
) -> str:
    """Access token court ; `company_id`/`site_id` portent le contexte actif."""
    now = datetime.now(UTC)
    expire = now + (expires_delta or ACCESS_TOKEN_EXPIRE)
    payload: dict[str, Any] = {
        "sub": str(subject),
        "exp": expire,
        "type": "access",
        "iat": now,
        "company_id": company_id,
        "site_id": site_id,
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def decode_token(token: str) -> dict[str, Any] | None:
    try:
        return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    except (JWTError, ValidationError):
        return None


# ── Jetons opaques (refresh, réinitialisation) ──────────────────────────────


def generate_opaque_token() -> str:
    return secrets.token_urlsafe(48)


def hash_opaque_token(raw_token: str) -> str:
    """Hash déterministe (SHA-256 + secret) : permet la recherche en base."""
    return hashlib.sha256(f"{settings.secret_key}:{raw_token}".encode()).hexdigest()
