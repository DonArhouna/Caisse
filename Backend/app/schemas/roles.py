from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RoleIn(BaseModel):
    code: str = Field(..., min_length=2, max_length=50, pattern=r"^[a-z0-9_\-]+$")
    name: str = Field(..., min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    company_id: int | None = None
    is_active: bool = True
    permissions: list[str] = []


class RoleUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None
    permissions: list[str] | None = None


class PermissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    module: str
    action: str
    description: str | None


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str | None
    company_id: int | None
    is_system: bool
    is_active: bool
    created_at: datetime
    permissions: list[str] = []


class PermissionMatrixRow(BaseModel):
    permission: str
    module: str
    action: str
    roles: dict[str, bool]


class PermissionMatrixOut(BaseModel):
    roles: list[RoleOut]
    permissions: list[PermissionOut]
    matrix: list[PermissionMatrixRow]
