from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int


class UserRoleAssignmentIn(BaseModel):
    role_id: int
    company_id: int | None = None
    site_id: int | None = None


class UserRoleAssignmentOut(BaseModel):
    id: int
    role_id: int
    role_code: str
    role_name: str
    company_id: int | None
    site_id: int | None
    is_active: bool


class UserCreateIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=200)
    username: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=50)
    is_active: bool = True
    must_change_password: bool = True
    roles: list[UserRoleAssignmentIn] = []


class UserUpdateIn(BaseModel):
    email: str | None = Field(default=None, min_length=3, max_length=255)
    full_name: str | None = Field(default=None, max_length=200)
    username: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=50)
    is_active: bool | None = None
    avatar_id: str | None = Field(default=None, max_length=100)
    locale: str | None = Field(default=None, max_length=10)
    theme: str | None = Field(default=None, max_length=10)


class UserOut(BaseModel):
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
    locked_until: datetime | None
    must_change_password: bool
    last_login_at: datetime | None
    locale: str
    theme: str
    created_at: datetime
    roles: list[UserRoleAssignmentOut] = []


class UserLockIn(BaseModel):
    lock: bool = True


class AdminPasswordResetIn(BaseModel):
    new_password: str = Field(..., min_length=8, max_length=128)


class UserRolesIn(BaseModel):
    roles: list[UserRoleAssignmentIn]
