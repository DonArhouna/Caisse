import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

COLOR_PATTERN = r"^#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$"


# ── Catégories ─────────────────────────────────────────────────────────────


class CategoryIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=30)
    name: str = Field(..., min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    parent_id: int | None = None
    color: str | None = Field(default=None, pattern=COLOR_PATTERN)
    icon: str | None = Field(default=None, max_length=50)
    sort_order: int = 0
    is_active: bool = True


class CategoryUpdateIn(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=30)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    parent_id: int | None = None
    color: str | None = Field(default=None, pattern=COLOR_PATTERN)
    icon: str | None = Field(default=None, max_length=50)
    sort_order: int | None = None
    is_active: bool | None = None


class CategoryNode(BaseModel):
    id: int
    code: str
    name: str
    description: str | None = None
    parent_id: int | None = None
    color: str | None = None
    icon: str | None = None
    sort_order: int = 0
    depth: int = 0
    is_active: bool = True
    children: list["CategoryNode"] = []


CategoryNode.model_rebuild()


# ── Articles ───────────────────────────────────────────────────────────────


class ProductVariantIn(BaseModel):
    code: str | None = Field(default=None, max_length=50)
    name: str = Field(..., min_length=1, max_length=120)
    attributes: str | None = Field(default=None, max_length=1000)
    barcode: str | None = Field(default=None, max_length=50)
    price_override: Decimal | None = None
    is_active: bool = True


class ProductIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=30)
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    category_id: int | None = None
    unit_of_measure: str = Field(default="piece", max_length=20)
    purchase_price: Decimal | None = Field(default=None, ge=0)
    sale_price: Decimal | None = Field(default=None, ge=0)
    sale_price_incl_tax: bool = False
    tax_code_id: uuid.UUID | None = None
    supplier_id: int | None = None
    barcode: str | None = Field(default=None, max_length=50)
    qr_payload: str | None = Field(default=None, max_length=500)
    stock_min: Decimal | None = Field(default=None, ge=0)
    stock_max: Decimal | None = Field(default=None, ge=0)
    stock_reorder: Decimal | None = Field(default=None, ge=0)
    tracks_expiry: bool = False
    expiry_date: date | None = None
    shelf_life_days: int | None = Field(default=None, ge=0)
    is_active: bool = True
    is_sold_by_unit: bool = True
    weight: Decimal | None = Field(default=None, ge=0)
    volume: Decimal | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=1000)
    variants: list[ProductVariantIn] | None = None


class ProductUpdateIn(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=30)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    category_id: int | None = None
    unit_of_measure: str | None = Field(default=None, max_length=20)
    purchase_price: Decimal | None = Field(default=None, ge=0)
    sale_price: Decimal | None = Field(default=None, ge=0)
    sale_price_incl_tax: bool | None = None
    tax_code_id: uuid.UUID | None = None
    supplier_id: int | None = None
    barcode: str | None = Field(default=None, max_length=50)
    qr_payload: str | None = Field(default=None, max_length=500)
    stock_min: Decimal | None = Field(default=None, ge=0)
    stock_max: Decimal | None = Field(default=None, ge=0)
    stock_reorder: Decimal | None = Field(default=None, ge=0)
    tracks_expiry: bool | None = None
    expiry_date: date | None = None
    shelf_life_days: int | None = Field(default=None, ge=0)
    is_active: bool | None = None
    is_sold_by_unit: bool | None = None
    weight: Decimal | None = Field(default=None, ge=0)
    volume: Decimal | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=1000)
    variants: list[ProductVariantIn] | None = None


class ProductVariantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    attributes: str | None
    barcode: str | None
    price_override: Decimal | None
    is_active: bool


class ProductOut(BaseModel):
    id: int
    code: str
    name: str
    description: str | None
    category_id: int | None
    image_url: str | None
    image_thumbnail_url: str | None
    barcode: str | None
    barcode_type: str
    qr_payload: str | None
    unit_of_measure: str
    purchase_price: Decimal | None
    sale_price: Decimal | None
    sale_price_incl_tax: bool
    tax_code_id: uuid.UUID | None
    supplier_id: int | None
    stock_min: Decimal | None
    stock_max: Decimal | None
    stock_reorder: Decimal | None
    stock_quantity: Decimal | None = None
    tracks_expiry: bool
    expiry_date: date | None
    shelf_life_days: int | None
    has_variants: bool
    is_active: bool
    is_sold_by_unit: bool
    weight: Decimal | None
    volume: Decimal | None
    notes: str | None
    created_at: datetime
    updated_at: datetime
    variants: list[ProductVariantOut] = []


# ── Étiquettes ─────────────────────────────────────────────────────────────


class LabelItemIn(BaseModel):
    product_id: int
    quantity: int = Field(default=1, ge=1, le=500)


class LabelsIn(BaseModel):
    items: list[LabelItemIn] = Field(..., min_length=1, max_length=500)
    sheet_format: str | None = Field(default=None, max_length=30)


class SheetFormatOut(BaseModel):
    code: str
    description: str
    columns: int
    rows: int
