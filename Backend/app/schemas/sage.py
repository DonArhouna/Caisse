from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SageMappingIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=30)
    company_id: int = Field(..., ge=1)
    mapping_type: str = Field(..., min_length=1)
    external_code: str = Field(..., min_length=1)
    internal_code: str = Field(..., min_length=1)
    internal_name: str | None = None
    direction: str = "dr"
    account_code: str | None = None
    notes: str | None = None


class SageMappingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    company_id: int
    mapping_type: str
    external_code: str
    internal_code: str
    internal_name: str | None
    direction: str
    account_code: str | None
    notes: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class SageSyncJobIn(BaseModel):
    company_id: int = Field(..., ge=1)
    job_type: str = Field(..., min_length=1)
    resource_type: str | None = None
    resource_id: int | None = None
    payload: str | None = None
    max_attempts: int = Field(default=3, ge=1)


class SageSyncJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    job_type: str
    resource_type: str | None
    resource_id: int | None
    status: str
    payload: str | None
    result: str | None
    attempts: int
    max_attempts: int
    scheduled_at: datetime | None
    started_at: datetime | None
    finished_at: datetime | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class SageExportFileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    job_id: int | None
    export_type: str
    file_name: str
    file_path: str
    file_type: str
    status: str
    records_count: int
    uploaded_at: datetime | None
    uploaded_by_id: int | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class SageConnectionTestOut(BaseModel):
    success: bool
    message: str
    details: dict | None = None
