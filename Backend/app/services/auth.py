"""Authentification : login, rotation de refresh token, verrouillage, mots de passe."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.rate_limit import (
    RateLimitExceeded,
    get_login_rate_limiter,
    login_rate_limit_key,
)
from app.core.security import (
    ACCESS_TOKEN_EXPIRE,
    REFRESH_TOKEN_EXPIRE,
    create_access_token,
    generate_opaque_token,
    hash_opaque_token,
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.models.auth import LoginHistory, PasswordResetToken, RefreshToken
from app.models.organization import Company, Currency, Site
from app.models.users import User, UserRole
from app.services.audit import log_action, serialize_details


class AuthError(Exception):
    """Erreur d'authentification métier (traduite en HTTP par la route)."""

    def __init__(self, message: str, *, code: str = "auth_error", status_code: int = 401) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


@dataclass
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int
    refresh_expires_in: int


@dataclass
class ContextChoice:
    company_id: int
    company_name: str
    company_code: str
    sites: list[Site]
    # Devise de la société : le frontend formate les montants sans appel supplémentaire.
    currency_code: str = ""
    currency_symbol: str = ""
    currency_decimals: int = 2


def _now() -> datetime:
    return datetime.now(UTC)


async def _record_login(
    session: AsyncSession,
    *,
    user: User | None,
    email: str,
    success: bool,
    reason: str | None,
    ip: str | None,
    user_agent: str | None,
) -> None:
    session.add(
        LoginHistory(
            user_id=user.id if user else None,
            email=email.lower()[:255],
            success=success,
            failure_reason=reason,
            ip_address=ip,
            user_agent=(user_agent or "")[:500] or None,
        )
    )


async def _default_context(session: AsyncSession, user: User) -> tuple[int | None, int | None]:
    """Première société/site auxquels l'utilisateur est affecté."""
    rows = (
        (
            await session.execute(
                select(UserRole)
                .where(UserRole.user_id == user.id, UserRole.is_active.is_(True))
                .order_by(UserRole.company_id.nulls_last(), UserRole.site_id.nulls_last())
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        if row.company_id is not None:
            return row.company_id, row.site_id
    return None, None


async def _issue_tokens(
    session: AsyncSession,
    user: User,
    company_id: int | None,
    site_id: int | None,
    *,
    family_id: uuid.UUID | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> TokenPair:
    raw_refresh = generate_opaque_token()
    now = _now()
    session.add(
        RefreshToken(
            user_id=user.id,
            company_id=company_id,
            site_id=site_id,
            token_hash=hash_opaque_token(raw_refresh),
            family_id=family_id or uuid.uuid4(),
            expires_at=now + REFRESH_TOKEN_EXPIRE,
            ip_address=ip,
            user_agent=(user_agent or "")[:500] or None,
        )
    )
    access = create_access_token(user.id, company_id=company_id, site_id=site_id)
    return TokenPair(
        access_token=access,
        refresh_token=raw_refresh,
        expires_in=int(ACCESS_TOKEN_EXPIRE.total_seconds()),
        refresh_expires_in=int(REFRESH_TOKEN_EXPIRE.total_seconds()),
    )


async def authenticate_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    ip: str | None = None,
    user_agent: str | None = None,
) -> tuple[User, TokenPair]:
    limiter = get_login_rate_limiter()
    key = login_rate_limit_key(ip, email)
    try:
        await limiter.check(key)
    except RateLimitExceeded as exc:
        raise AuthError(
            f"Trop de tentatives. Réessayez dans {exc.retry_after} secondes.",
            code="rate_limited",
            status_code=429,
        ) from exc

    user = (await session.execute(select(User).where(func.lower(User.email) == email.lower()))).scalar_one_or_none()

    if user is None:
        await limiter.hit(key)
        await _record_login(
            session,
            user=None,
            email=email,
            success=False,
            reason="unknown_email",
            ip=ip,
            user_agent=user_agent,
        )
        await session.flush()
        raise AuthError("Identifiants invalides", code="invalid_credentials")

    if not user.is_active:
        await _record_login(
            session,
            user=user,
            email=email,
            success=False,
            reason="inactive",
            ip=ip,
            user_agent=user_agent,
        )
        await session.flush()
        raise AuthError("Compte désactivé", code="inactive_user", status_code=403)

    now = _now()
    if user.is_locked:
        if user.locked_until is not None and user.locked_until <= now:
            user.is_locked = False
            user.locked_until = None
            user.failed_login_attempts = 0
        else:
            await _record_login(
                session,
                user=user,
                email=email,
                success=False,
                reason="locked",
                ip=ip,
                user_agent=user_agent,
            )
            await session.flush()
            until = user.locked_until.isoformat() if user.locked_until else "indéfini"
            raise AuthError(f"Compte verrouillé jusqu'à {until}", code="account_locked", status_code=423)

    if not verify_password(password, user.hashed_password):
        await limiter.hit(key)
        user.failed_login_attempts += 1
        locked = False
        if user.failed_login_attempts >= settings.max_failed_login_attempts:
            user.is_locked = True
            user.locked_at = now
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
            locked = True
            await log_action(
                session,
                action="auth.account_locked",
                actor_user_id=user.id,
                description=f"Verrouillage après {user.failed_login_attempts} échecs",
                ip_address=ip,
                user_agent=user_agent,
            )
        await _record_login(
            session,
            user=user,
            email=email,
            success=False,
            reason="bad_password",
            ip=ip,
            user_agent=user_agent,
        )
        await session.flush()
        if locked:
            raise AuthError("Compte verrouillé après trop de tentatives", code="account_locked", status_code=423)
        raise AuthError("Identifiants invalides", code="invalid_credentials")

    # Succès : réinitialisation du compteur, rehash éventuel, contexte par défaut.
    if password_needs_rehash(user.hashed_password):
        user.hashed_password = hash_password(password)
    user.failed_login_attempts = 0
    user.is_locked = False
    user.locked_until = None
    user.last_login_at = now
    user.last_login_ip = ip
    company_id, site_id = await _default_context(session, user)
    pair = await _issue_tokens(session, user, company_id, site_id, ip=ip, user_agent=user_agent)
    await _record_login(session, user=user, email=email, success=True, reason=None, ip=ip, user_agent=user_agent)
    await log_action(
        session,
        action="auth.login",
        actor_user_id=user.id,
        company_id=company_id,
        site_id=site_id,
        resource_type="user",
        resource_id=user.id,
        description="Connexion réussie",
        ip_address=ip,
        user_agent=user_agent,
    )
    await session.flush()
    await limiter.reset(key)
    return user, pair


async def rotate_refresh_token(
    session: AsyncSession,
    *,
    raw_token: str,
    ip: str | None = None,
    user_agent: str | None = None,
) -> TokenPair:
    token_hash = hash_opaque_token(raw_token)
    row = (
        await session.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update())
    ).scalar_one_or_none()
    if row is None:
        raise AuthError("Refresh token invalide", code="invalid_refresh_token")

    now = _now()
    if row.revoked_at is not None:
        # Réutilisation d'un token révoqué : on révoque toute la famille par précaution.
        await revoke_family(session, row.family_id, reason="reuse_detected")
        await log_action(
            session,
            action="auth.refresh_reuse",
            actor_user_id=row.user_id,
            description="Réutilisation d'un refresh token révoqué",
            ip_address=ip,
        )
        await session.flush()
        raise AuthError("Refresh token révoqué", code="refresh_revoked")

    if row.used_at is not None:
        await revoke_family(session, row.family_id, reason="reuse_detected")
        await session.flush()
        raise AuthError("Refresh token déjà utilisé", code="refresh_reused")

    if row.expires_at <= now:
        raise AuthError("Refresh token expiré", code="refresh_expired")

    user = await session.get(User, row.user_id)
    if user is None or not user.is_active or user.is_locked:
        raise AuthError("Utilisateur indisponible", code="user_unavailable", status_code=403)

    row.used_at = now
    row.revoked_at = now
    row.revoked_reason = "rotated"
    pair = await _issue_tokens(
        session,
        user,
        row.company_id,
        row.site_id,
        family_id=row.family_id,
        ip=ip,
        user_agent=user_agent,
    )
    await session.flush()
    return pair


async def revoke_family(session: AsyncSession, family_id: uuid.UUID, *, reason: str) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now(), revoked_reason=reason)
    )


async def revoke_token(session: AsyncSession, raw_token: str, *, reason: str = "logout") -> None:
    token_hash = hash_opaque_token(raw_token)
    row = (
        await session.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    ).scalar_one_or_none()
    if row is None:
        return
    await revoke_family(session, row.family_id, reason=reason)
    await session.flush()


async def revoke_all_user_tokens(session: AsyncSession, user_id: int, *, reason: str = "password_changed") -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now(), revoked_reason=reason)
    )


async def change_password(
    session: AsyncSession,
    user: User,
    *,
    current_password: str,
    new_password: str,
    ip: str | None = None,
) -> None:
    if not verify_password(current_password, user.hashed_password):
        raise AuthError("Mot de passe actuel incorrect", code="invalid_password", status_code=400)
    _validate_password(new_password)
    user.hashed_password = hash_password(new_password)
    user.password_changed_at = _now()
    user.must_change_password = False
    await revoke_all_user_tokens(session, user.id, reason="password_changed")
    await log_action(
        session,
        action="auth.password_changed",
        actor_user_id=user.id,
        resource_type="user",
        resource_id=user.id,
        description="Changement de mot de passe",
        ip_address=ip,
    )
    await session.flush()


def _validate_password(password: str) -> None:
    if len(password) < settings.password_min_length:
        raise AuthError(
            f"Le mot de passe doit contenir au moins {settings.password_min_length} caractères",
            code="weak_password",
            status_code=422,
        )


async def request_password_reset(session: AsyncSession, *, email: str, ip: str | None = None) -> str | None:
    """Crée un jeton de réinitialisation. Retourne le jeton brut hors production."""
    user = (await session.execute(select(User).where(func.lower(User.email) == email.lower()))).scalar_one_or_none()
    if user is None or not user.is_active:
        # Réponse identique pour ne pas révéler l'existence du compte.
        return None
    raw_token = generate_opaque_token()
    session.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_opaque_token(raw_token),
            expires_at=_now() + timedelta(minutes=settings.password_reset_token_expire_minutes),
            requested_ip=ip,
        )
    )
    await log_action(
        session,
        action="auth.password_reset_requested",
        actor_user_id=user.id,
        resource_type="user",
        resource_id=user.id,
        ip_address=ip,
    )
    await session.flush()
    if settings.app_env == "production":
        return None
    return raw_token


async def reset_password(session: AsyncSession, *, raw_token: str, new_password: str, ip: str | None = None) -> User:
    _validate_password(new_password)
    row = (
        await session.execute(
            select(PasswordResetToken)
            .where(PasswordResetToken.token_hash == hash_opaque_token(raw_token))
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None or row.used_at is not None or row.expires_at <= _now():
        raise AuthError("Jeton de réinitialisation invalide ou expiré", code="invalid_reset_token", status_code=400)
    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AuthError("Utilisateur indisponible", code="user_unavailable", status_code=403)
    user.hashed_password = hash_password(new_password)
    user.password_changed_at = _now()
    user.must_change_password = False
    user.is_locked = False
    user.locked_until = None
    user.failed_login_attempts = 0
    row.used_at = _now()
    await revoke_all_user_tokens(session, user.id, reason="password_reset")
    await log_action(
        session,
        action="auth.password_reset",
        actor_user_id=user.id,
        resource_type="user",
        resource_id=user.id,
        description="Réinitialisation de mot de passe",
        ip_address=ip,
    )
    await session.flush()
    return user


async def available_contexts(session: AsyncSession, user: User) -> list[ContextChoice]:
    """Sociétés/sites où l'utilisateur peut basculer."""
    if user.is_superuser:
        companies = (await session.execute(select(Company).where(Company.deleted_at.is_(None)))).scalars().all()
    else:
        company_ids = set(
            (
                await session.execute(
                    select(UserRole.company_id).where(
                        UserRole.user_id == user.id,
                        UserRole.is_active.is_(True),
                        UserRole.company_id.is_not(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        if not company_ids:
            return []
        companies = (
            (await session.execute(select(Company).where(Company.id.in_(company_ids), Company.deleted_at.is_(None))))
            .scalars()
            .all()
        )

    currency_rows = (await session.execute(select(Currency.code, Currency.symbol, Currency.decimals))).all()
    currencies = {code: (symbol, decimals) for code, symbol, decimals in currency_rows}

    choices: list[ContextChoice] = []
    for company in companies:
        sites = (
            (
                await session.execute(
                    select(Site).where(Site.company_id == company.id, Site.deleted_at.is_(None)).order_by(Site.name)
                )
            )
            .scalars()
            .all()
        )
        symbol, decimals = currencies.get(company.currency_code, ("", 2))
        choices.append(
            ContextChoice(
                company_id=company.id,
                company_name=company.name,
                company_code=company.code,
                sites=list(sites),
                currency_code=company.currency_code,
                currency_symbol=symbol,
                currency_decimals=decimals,
            )
        )
    return choices


async def validate_context(session: AsyncSession, user: User, company_id: int, site_id: int | None) -> None:
    if user.is_superuser:
        company = await session.get(Company, company_id)
        if company is None or company.deleted_at is not None:
            raise AuthError("Société introuvable", code="invalid_context", status_code=400)
        if site_id is not None:
            site = await session.get(Site, site_id)
            if site is None or site.company_id != company_id:
                raise AuthError("Site invalide pour cette société", code="invalid_context", status_code=400)
        return
    stmt = select(UserRole).where(
        UserRole.user_id == user.id,
        UserRole.is_active.is_(True),
        UserRole.company_id == company_id,
    )
    roles = list((await session.execute(stmt)).scalars().all())
    if not roles:
        raise AuthError("Société non autorisée", code="invalid_context", status_code=403)
    if site_id is not None:
        allowed = any(r.site_id in (None, site_id) for r in roles)
        if not allowed:
            raise AuthError("Site non autorisé", code="invalid_context", status_code=403)


async def switch_context(
    session: AsyncSession,
    user: User,
    *,
    company_id: int,
    site_id: int | None,
    ip: str | None = None,
) -> TokenPair:
    await validate_context(session, user, company_id, site_id)
    pair = await _issue_tokens(session, user, company_id, site_id, ip=ip)
    await log_action(
        session,
        action="auth.context_switched",
        actor_user_id=user.id,
        company_id=company_id,
        site_id=site_id,
        description="Changement de contexte société/site",
        details=serialize_details({"company_id": company_id, "site_id": site_id}),
        ip_address=ip,
    )
    await session.flush()
    return pair


async def create_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    full_name: str | None = None,
    username: str | None = None,
) -> User:
    _validate_password(password)
    user = User(
        username=username,
        email=email.lower(),
        hashed_password=hash_password(password),
        full_name=full_name,
        is_active=True,
        locale="fr",
        theme="light",
        password_changed_at=_now(),
    )
    session.add(user)
    await session.flush()
    return user
