import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

# === Référence ===


class LegalizationCountryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    currency_code: str
    default_nif_format: str | None
    default_rccm_format: str | None
    fiscal_id_pattern: str | None
    numbering_rules: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CurrencyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    symbol: str
    decimals: int
    thousands_sep: str
    decimal_sep: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CurrencyRateIn(BaseModel):
    currency_code: str
    base_currency_code: str
    rate: float
    rate_date: datetime
    is_active: bool = True


class CurrencyRateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    currency_code: str
    base_currency_code: str
    rate: float
    rate_date: datetime
    is_active: bool
    created_at: datetime
    updated_at: datetime


class TaxCodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: int
    code: str
    name: str
    rate: float
    account_code: str | None
    validity_start: date | None
    validity_end: date | None
    is_active: bool
    is_recoverable: bool
    type: str
    created_at: datetime
    updated_at: datetime


class TaxRegimeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: int
    code: str
    name: str
    description: str | None
    default_tax_codes: str | None
    applies_to_sales: bool
    applies_to_purchases: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class PaymentMethodOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    type: str
    currency_code: str | None
    requires_reference: bool
    is_active: bool
    is_cash: bool
    created_at: datetime
    updated_at: datetime


class PaymentMethodIn(BaseModel):
    code: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    type: str
    currency_code: str | None = None
    requires_reference: bool = False
    is_cash: bool = False


# === Société ===


class CompanyIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=20)
    name: str = Field(..., min_length=1, max_length=200)
    legal_name: str | None = None
    country_code: str | None = None
    currency_code: str = Field(..., min_length=3)
    tax_regime_id: uuid.UUID | None = None
    fiscal_year_start_month: int = Field(default=1, ge=1, le=12)
    fiscal_year_end_month: int = Field(default=12, ge=1, le=12)
    addresses: str | None = None
    phone: str | None = None
    email: str | None = None
    vat_number: str | None = None
    sage_code: str | None = None


class CompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    legal_name: str | None
    country_code: str | None
    currency_code: str
    tax_regime_id: uuid.UUID | None
    fiscal_year_start_month: int
    fiscal_year_end_month: int
    addresses: str | None
    phone: str | None
    email: str | None
    vat_number: str | None
    sage_code: str | None
    sage_sync_status: str
    sage_last_sync_at: datetime | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


# === Site ===


class SiteIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=20)
    company_id: int = Field(..., ge=1)
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    address: str | None = None
    phone: str | None = None
    email: str | None = None
    sage_code: str | None = None


class SiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    company_id: int
    name: str
    description: str | None
    address: str | None
    phone: str | None
    email: str | None
    is_active: bool
    sage_code: str | None
    sage_sync_status: str
    sage_last_sync_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SiteListResponse(BaseModel):
    items: list[SiteOut]
    total: int
    page: int
    page_size: int
    pages: int


# === Dépôt ===


class WarehouseIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=20)
    site_id: int = Field(..., ge=1)
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    address: str | None = None
    sage_code: str | None = None


class WarehouseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    site_id: int
    name: str
    description: str | None
    address: str | None
    is_active: bool
    sage_code: str | None
    sage_sync_status: str
    sage_last_sync_at: datetime | None
    created_at: datetime
    updated_at: datetime


# === Caisse ===


class CashRegisterIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=20)
    site_id: int = Field(..., ge=1)
    name: str = Field(..., min_length=1, max_length=200)
    default_warehouse_id: int | None = None
    opening_balance: float = 0.0
    receipt_printer_type: str = "browser"
    receipt_print_width_mm: int = 80
    logo_id: str | None = None
    settings: str | None = None


class CashRegisterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    site_id: int
    name: str
    default_warehouse_id: int | None
    opening_balance: float
    is_active: bool
    receipt_printer_type: str
    receipt_print_width_mm: int
    logo_id: str | None
    settings: str | None
    created_at: datetime
    updated_at: datetime
