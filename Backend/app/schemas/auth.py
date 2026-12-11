from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class LoginIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class RefreshIn(BaseModel):
    """Le refresh token voyage par cookie HttpOnly ; ce corps est optionnel.

    Il reste accepté pour les clients hors navigateur (CLI, tests) qui ne
    peuvent pas manipuler de cookie.
    """

    refresh_token: str | None = Field(default=None, min_length=10)


class LogoutIn(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=10)


class ContextIn(BaseModel):
    company_id: int
    site_id: int | None = None


class ChangePasswordIn(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class ForgotPasswordIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)


class ResetPasswordIn(BaseModel):
    token: str = Field(..., min_length=10)
    new_password: str = Field(..., min_length=8, max_length=128)


class TokenPairOut(BaseModel):
    """Réponse de rotation : le refresh token est posé en cookie, jamais renvoyé."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    refresh_expires_in: int


class SiteBriefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str


class ContextOut(BaseModel):
    company_id: int
    company_name: str
    company_code: str
    sites: list[SiteBriefOut]
    # Devise et décimales : source de formatage des montants côté frontend.
    currency_code: str = ""
    currency_symbol: str = ""
    currency_decimals: int = 2


class RoleBriefOut(BaseModel):
    id: int
    code: str
    name: str
    company_id: int | None = None
    site_id: int | None = None


class UserProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str | None
    email: str
    phone: str | None
    full_name: str | None
    avatar_id: str | None
    is_active: bool
    is_superuser: bool
    is_locked: bool
    must_change_password: bool
    locale: str
    theme: str
    last_login_at: datetime | None
    created_at: datetime


class ActiveContextOut(BaseModel):
    company_id: int | None = None
    site_id: int | None = None


class MeOut(BaseModel):
    user: UserProfileOut
    context: ActiveContextOut
    roles: list[RoleBriefOut]
    permissions: list[str]
    contexts: list[ContextOut]


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    refresh_expires_in: int
    user: UserProfileOut
    context: ActiveContextOut
    roles: list[RoleBriefOut]
    permissions: list[str]
    contexts: list[ContextOut]


class MessageOut(BaseModel):
    message: str
