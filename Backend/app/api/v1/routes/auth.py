import logging
from typing import cast

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import Response as StarletteResponse

from app.api.deps import RequestContext, build_context, client_meta, get_current_context
from app.core.config import settings
from app.core.database import get_session
from app.core.permissions import ALL_PERMISSION_CODES
from app.core.security import decode_token
from app.models.auth import LoginHistory
from app.models.users import Role, UserRole
from app.schemas.auth import (
    ChangePasswordIn,
    ContextIn,
    ContextOut,
    ForgotPasswordIn,
    LoginIn,
    LoginOut,
    LogoutIn,
    MeOut,
    MessageOut,
    RefreshIn,
    ResetPasswordIn,
    RoleBriefOut,
    SiteBriefOut,
    TokenPairOut,
    UserProfileOut,
)
from app.services import auth as auth_service
from app.services.audit import log_action

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE_PATH = f"{settings.api_prefix}/auth"


def _http(exc: auth_service.AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    """Pose le refresh token en cookie HttpOnly (jamais lisible par le JS)."""
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=raw_token,
        max_age=int(auth_service.REFRESH_TOKEN_EXPIRE.total_seconds()),
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite=cast("str", settings.refresh_cookie_samesite.lower()),  # type: ignore[arg-type]
        path=REFRESH_COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite=cast("str", settings.refresh_cookie_samesite.lower()),  # type: ignore[arg-type]
    )


def _refresh_from_request(request: Request, fallback: str | None) -> str | None:
    return request.cookies.get(settings.refresh_cookie_name) or fallback


async def _roles(session: AsyncSession, ctx: RequestContext) -> list[RoleBriefOut]:
    if not ctx.role_ids:
        return []
    rows = (
        await session.execute(
            select(UserRole, Role)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                UserRole.user_id == ctx.user.id,
                UserRole.role_id.in_(ctx.role_ids),
                UserRole.is_active.is_(True),
                UserRole.deleted_at.is_(None),
            )
        )
    ).all()
    return [
        RoleBriefOut(
            id=role.id,
            code=role.code,
            name=role.name,
            company_id=user_role.company_id,
            site_id=user_role.site_id,
        )
        for user_role, role in rows
    ]


async def _contexts(session: AsyncSession, ctx: RequestContext) -> list[ContextOut]:
    choices = await auth_service.available_contexts(session, ctx.user)
    return [
        ContextOut(
            company_id=c.company_id,
            company_name=c.company_name,
            company_code=c.company_code,
            sites=[SiteBriefOut(id=s.id, code=s.code, name=s.name) for s in c.sites],
            currency_code=c.currency_code,
            currency_symbol=c.currency_symbol,
            currency_decimals=c.currency_decimals,
        )
        for c in choices
    ]


def _permissions(ctx: RequestContext) -> list[str]:
    if ctx.is_superuser:
        return sorted(ALL_PERMISSION_CODES)
    return sorted(ctx.permissions)


@router.post("/login", response_model=LoginOut, summary="Connexion (email + mot de passe)")
async def login(
    payload: LoginIn,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
):
    ip, user_agent = client_meta(request)
    try:
        user, pair = await auth_service.authenticate_user(
            session, email=payload.email, password=payload.password, ip=ip, user_agent=user_agent
        )
        await session.commit()
    except auth_service.AuthError as exc:
        await session.commit()  # conserver l'historique d'échec et le verrouillage
        raise _http(exc) from exc

    # Contexte réellement inscrit dans le token (société/site par défaut).
    claims = decode_token(pair.access_token) or {}
    ctx = await build_context(session, user, claims.get("company_id"), claims.get("site_id"))
    _set_refresh_cookie(response, pair.refresh_token)
    return LoginOut(
        access_token=pair.access_token,
        expires_in=pair.expires_in,
        refresh_expires_in=pair.refresh_expires_in,
        user=UserProfileOut.model_validate(user),
        context={"company_id": ctx.company_id, "site_id": ctx.site_id},
        roles=await _roles(session, ctx),
        permissions=_permissions(ctx),
        contexts=await _contexts(session, ctx),
    )


@router.post("/refresh", response_model=TokenPairOut, summary="Rotation du refresh token (cookie HttpOnly)")
async def refresh(
    request: Request,
    response: Response,
    payload: RefreshIn | None = None,
    session: AsyncSession = Depends(get_session),
):
    ip, user_agent = client_meta(request)
    raw_token = _refresh_from_request(request, payload.refresh_token if payload else None)
    if not raw_token:
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=401, detail="Refresh token absent")
    try:
        pair = await auth_service.rotate_refresh_token(session, raw_token=raw_token, ip=ip, user_agent=user_agent)
        await session.commit()
    except auth_service.AuthError as exc:
        await session.commit()
        _clear_refresh_cookie(response)
        raise _http(exc) from exc
    _set_refresh_cookie(response, pair.refresh_token)
    return TokenPairOut(
        access_token=pair.access_token,
        expires_in=pair.expires_in,
        refresh_expires_in=pair.refresh_expires_in,
    )


@router.post("/logout", response_model=MessageOut, summary="Déconnexion (révoque la famille de tokens)")
async def logout(
    request: Request,
    response: Response,
    payload: LogoutIn | None = None,
    ctx: RequestContext = Depends(get_current_context),
    session: AsyncSession = Depends(get_session),
):
    raw_token = _refresh_from_request(request, payload.refresh_token if payload else None)
    if raw_token:
        await auth_service.revoke_token(session, raw_token, reason="logout")
    await log_action(
        session,
        action="auth.logout",
        actor_user_id=ctx.user.id,
        company_id=ctx.company_id,
        site_id=ctx.site_id,
        description="Déconnexion",
    )
    await session.commit()
    _clear_refresh_cookie(response)
    return MessageOut(message="Déconnecté")


@router.get("/me", response_model=MeOut, summary="Profil, rôles, permissions et contextes")
async def me(
    ctx: RequestContext = Depends(get_current_context),
    session: AsyncSession = Depends(get_session),
):
    return MeOut(
        user=UserProfileOut.model_validate(ctx.user),
        context={"company_id": ctx.company_id, "site_id": ctx.site_id},
        roles=await _roles(session, ctx),
        permissions=_permissions(ctx),
        contexts=await _contexts(session, ctx),
    )


@router.get("/contexts", response_model=list[ContextOut], summary="Sociétés/sites disponibles")
async def contexts(
    ctx: RequestContext = Depends(get_current_context),
    session: AsyncSession = Depends(get_session),
):
    return await _contexts(session, ctx)


@router.post("/context", response_model=TokenPairOut, summary="Changer de société/site actif")
async def switch_context(
    payload: ContextIn,
    request: Request,
    response: Response,
    ctx: RequestContext = Depends(get_current_context),
    session: AsyncSession = Depends(get_session),
):
    ip, _ = client_meta(request)
    try:
        pair = await auth_service.switch_context(
            session, ctx.user, company_id=payload.company_id, site_id=payload.site_id, ip=ip
        )
        await session.commit()
    except auth_service.AuthError as exc:
        raise _http(exc) from exc
    _set_refresh_cookie(response, pair.refresh_token)
    return TokenPairOut(
        access_token=pair.access_token,
        expires_in=pair.expires_in,
        refresh_expires_in=pair.refresh_expires_in,
    )


@router.post("/change-password", response_model=MessageOut, summary="Changer son mot de passe")
async def change_password(
    payload: ChangePasswordIn,
    request: Request,
    response: Response,
    ctx: RequestContext = Depends(get_current_context),
    session: AsyncSession = Depends(get_session),
):
    ip, _ = client_meta(request)
    try:
        await auth_service.change_password(
            session,
            ctx.user,
            current_password=payload.current_password,
            new_password=payload.new_password,
            ip=ip,
        )
        await session.commit()
    except auth_service.AuthError as exc:
        raise _http(exc) from exc
    _clear_refresh_cookie(response)
    return MessageOut(message="Mot de passe modifié, reconnexion nécessaire")


@router.post("/forgot-password", response_model=MessageOut, summary="Demander une réinitialisation")
async def forgot_password(
    payload: ForgotPasswordIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> MessageOut:
    """Réponse strictement identique que l'email existe ou non (anti-énumération).

    Le jeton n'est **jamais** renvoyé au client : hors production il est écrit
    dans les logs applicatifs pour permettre un test manuel.
    """
    ip, _ = client_meta(request)
    token = await auth_service.request_password_reset(session, email=payload.email, ip=ip)
    await session.commit()
    if token is not None and settings.app_env != "production":
        logger.info("Jeton de réinitialisation (dev) pour %s : %s", payload.email.lower(), token)
    return MessageOut(message="Si un compte existe, un lien de réinitialisation a été envoyé.")


@router.post("/reset-password", response_model=MessageOut, summary="Réinitialiser un mot de passe")
async def reset_password(payload: ResetPasswordIn, request: Request, session: AsyncSession = Depends(get_session)):
    ip, _ = client_meta(request)
    try:
        await auth_service.reset_password(session, raw_token=payload.token, new_password=payload.new_password, ip=ip)
        await session.commit()
    except auth_service.AuthError as exc:
        raise _http(exc) from exc
    return MessageOut(message="Mot de passe réinitialisé")


@router.get("/login-history", summary="Historique de connexion de l'utilisateur courant")
async def login_history(
    ctx: RequestContext = Depends(get_current_context),
    session: AsyncSession = Depends(get_session),
    limit: int = 50,
):
    rows = (
        (
            await session.execute(
                select(LoginHistory)
                .where(LoginHistory.user_id == ctx.user.id)
                .order_by(LoginHistory.logged_at.desc())
                .limit(min(limit, 200))
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": row.id,
            "success": row.success,
            "failure_reason": row.failure_reason,
            "ip_address": row.ip_address,
            "user_agent": row.user_agent,
            "logged_at": row.logged_at,
        }
        for row in rows
    ]


@router.get("/settings", summary="Paramètres publics d'authentification")
async def auth_settings():
    return {
        "max_failed_login_attempts": settings.max_failed_login_attempts,
        "lockout_minutes": settings.lockout_minutes,
        "password_min_length": settings.password_min_length,
        "access_token_expire_minutes": settings.access_token_expire_minutes,
        "refresh_token_expire_days": settings.refresh_token_expire_days,
        "refresh_cookie_secure": settings.refresh_cookie_secure,
    }


# Importé en fin de module pour éviter un cycle d'import au chargement.
_ = StarletteResponse
