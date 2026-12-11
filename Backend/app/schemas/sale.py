from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SaleLineIn(BaseModel):
    product_code: str = Field(..., min_length=1)
    description: str | None = None
    quantity: float = Field(..., gt=0)
    unit_price: float = Field(..., ge=0)
    discount: float = Field(default=0, ge=0)
    discount_percent: float = Field(default=0, ge=0)
    tax_code: str | None = None
    tax_rate: float = Field(default=0, ge=0)
    tax_amount: float = Field(default=0, ge=0)
    line_total: float = Field(default=0, ge=0)
    warehouse_id: int = Field(..., ge=1)


class SaleLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_code: str
    description: str | None
    quantity: float
    unit_price: float
    discount: float
    discount_percent: float
    tax_code: str | None
    tax_rate: float
    tax_amount: float
    line_total: float
    warehouse_id: int
    created_at: datetime
    updated_at: datetime


class SalePaymentIn(BaseModel):
    payment_method_code: str = Field(..., min_length=1)
    amount: float = Field(..., ge=0)
    reference: str | None = None
    change: float = Field(default=0, ge=0)
    notes: str | None = None


class SalePaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    payment_method_code: str
    amount: float
    reference: str | None
    change: float
    notes: str | None
    created_at: datetime
    updated_at: datetime


class SaleIn(BaseModel):
    cash_session_id: int = Field(..., ge=1)
    cash_register_id: int = Field(..., ge=1)
    company_id: int = Field(..., ge=1)
    site_id: int = Field(..., ge=1)
    warehouse_id: int = Field(..., ge=1)
    customer_id: int | None = None
    user_id: int = Field(..., ge=1)
    payment_method_code: str | None = None
    status: str = "completed"
    sale_type: str = "point_of_sale"
    notes: str | None = None
    lines: list[SaleLineIn] = Field(default_factory=list)
    payments: list[SalePaymentIn] = Field(default_factory=list)


class SaleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    cash_session_id: int
    cash_register_id: int
    company_id: int
    site_id: int
    warehouse_id: int
    customer_id: int | None
    user_id: int
    payment_method_code: str | None
    status: str
    sale_type: str
    subtotal: float
    tax_total: float
    total_amount: float
    total_paid: float
    total_change: float
    notes: str | None
    voided_at: datetime | None
    voided_by_id: int | None
    voided_reason: str | None
    created_at_pos: datetime
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


# Facture


class InvoiceLineIn(BaseModel):
    product_code: str = Field(..., min_length=1)
    description: str | None = None
    quantity: float = Field(..., gt=0)
    unit_price: float = Field(..., ge=0)
    discount: float = Field(default=0, ge=0)
    discount_percent: float = Field(default=0, ge=0)
    tax_code: str | None = None
    tax_rate: float = Field(default=0, ge=0)
    tax_amount: float = Field(default=0, ge=0)
    line_total: float = Field(default=0, ge=0)


class InvoiceLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_code: str
    description: str | None
    quantity: float
    unit_price: float
    discount: float
    discount_percent: float
    tax_code: str | None
    tax_rate: float
    tax_amount: float
    line_total: float
    created_at: datetime
    updated_at: datetime


class InvoicePaymentIn(BaseModel):
    payment_method_code: str | None = None
    amount: float = Field(..., ge=0)
    reference: str | None = None
    paid_by_id: int = Field(..., ge=1)
    notes: str | None = None


class InvoicePaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    payment_method_code: str | None
    amount: float
    reference: str | None
    payment_date: datetime
    paid_by_id: int
    notes: str | None
    created_at: datetime
    updated_at: datetime


class InvoiceIn(BaseModel):
    customer_id: int = Field(..., ge=1)
    company_id: int = Field(..., ge=1)
    site_id: int = Field(..., ge=1)
    invoice_type: str = "sales"
    status: str = "draft"
    issue_date: datetime | None = None
    due_date: datetime | None = None
    notes: str | None = None
    payment_method_code: str | None = None
    lines: list[InvoiceLineIn] = Field(default_factory=list)
    payments: list[InvoicePaymentIn] = Field(default_factory=list)


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    customer_id: int
    company_id: int
    site_id: int
    invoice_type: str
    status: str
    issue_date: datetime | None
    due_date: datetime | None
    paid_date: datetime | None
    notes: str | None
    subtotal: float
    tax_total: float
    total_amount: float
    paid_amount: float
    remaining_amount: float
    payment_method_code: str | None
    sage_code: str | None
    sage_sync_status: str
    sage_last_sync_at: datetime | None
    voided_at: datetime | None
    voided_by_id: int | None
    voided_reason: str | None
    created_at: datetime
    updated_at: datetime


class ProformaLineIn(BaseModel):
    product_code: str = Field(..., min_length=1)
    description: str | None = None
    quantity: float = Field(..., gt=0)
    unit_price: float = Field(..., ge=0)
    discount: float = Field(default=0, ge=0)
    discount_percent: float = Field(default=0, ge=0)
    tax_code: str | None = None
    tax_rate: float = Field(default=0, ge=0)
    tax_amount: float = Field(default=0, ge=0)
    line_total: float = Field(default=0, ge=0)


class ProformaLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_code: str
    description: str | None
    quantity: float
    unit_price: float
    discount: float
    discount_percent: float
    tax_code: str | None
    tax_rate: float
    tax_amount: float
    line_total: float
    created_at: datetime
    updated_at: datetime


class ProformaIn(BaseModel):
    customer_id: int = Field(..., ge=1)
    company_id: int = Field(..., ge=1)
    site_id: int = Field(..., ge=1)
    status: str = "draft"
    issue_date: datetime | None = None
    due_date: datetime | None = None
    notes: str | None = None
    lines: list[ProformaLineIn] = Field(default_factory=list)
    converted_to_invoice_code: str | None = None


class ProformaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    customer_id: int
    company_id: int
    site_id: int
    status: str
    issue_date: datetime | None
    due_date: datetime | None
    notes: str | None
    subtotal: float
    tax_total: float
    total_amount: float
    converted_to_invoice_code: str | None
    created_at: datetime
    updated_at: datetime
