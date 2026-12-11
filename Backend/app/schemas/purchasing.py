from __future__ import annotations

# Pydantic résout ces types à l'exécution : ne pas les déplacer sous TYPE_CHECKING.
from datetime import date, datetime  # noqa: TC003
from decimal import Decimal  # noqa: TC003

from pydantic import BaseModel, Field


class SupplierContactIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    role: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=50)
    mobile: str | None = Field(default=None, max_length=50)
    is_primary: bool = False
    notes: str | None = Field(default=None, max_length=500)


class SupplierCreateIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=30)
    name: str = Field(..., min_length=1, max_length=200)
    contact_name: str | None = None
    email: str | None = None
    phone: str | None = None
    mobile: str | None = None
    address: str | None = None
    city: str | None = None
    country: str | None = None
    postal_code: str | None = None
    fiscal_id: str | None = None
    accounting_account: str | None = None
    bank_account: str | None = None
    currency_code: str | None = None
    payment_terms: str | None = None
    payment_terms_days: int = Field(default=30, ge=0, le=365)
    tax_regime_code: str | None = None
    notes: str | None = None
    credit_limit: Decimal | None = None
    external_id: str | None = None
    contacts: list[SupplierContactIn] | None = None


class SupplierUpdateIn(SupplierCreateIn):
    # PATCH partiel : les champs identifiants ne sont obligatoires qu'à la création.
    code: str | None = Field(default=None, min_length=1, max_length=30)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    contacts: list[SupplierContactIn] | None = None


class SupplierOut(BaseModel):
    id: int
    code: str
    name: str
    fiscal_id: str | None
    accounting_account: str | None
    currency_code: str | None
    payment_terms: str | None
    payment_terms_days: int
    credit_limit: Decimal
    outstanding_balance: Decimal
    external_id: str | None
    sage_sync_status: str
    sage_code: str | None
    contacts: list[dict]
    has_orders: bool = False


class SupplierProductIn(BaseModel):
    product_id: int
    supplier_reference: str | None = None
    purchase_price: Decimal | None = None
    lead_time_days: int | None = None
    min_order_quantity: Decimal | None = None
    is_primary: bool = False
    is_active: bool = True


class SupplierProductOut(BaseModel):
    id: int
    product_id: int
    product_code: str
    product_name: str
    supplier_reference: str | None
    purchase_price: Decimal
    lead_time_days: int | None
    min_order_quantity: Decimal
    is_primary: bool
    is_active: bool


# ── Bons de commande ───────────────────────────────────────────────────────


class PurchaseOrderLineIn(BaseModel):
    product_id: int
    quantity: Decimal = Field(..., gt=0)
    unit_price: Decimal = Field(default=0, ge=0)
    tax_rate: Decimal = Field(default=0, ge=0, le=100)
    description: str | None = None


class PurchaseOrderCreateIn(BaseModel):
    supplier_id: int
    warehouse_id: int
    lines: list[PurchaseOrderLineIn] = Field(..., min_length=1)
    reference: str | None = None
    notes: str | None = None
    expected_at: date | None = None


class PurchaseOrderLineOut(BaseModel):
    id: int
    product_id: int
    product_code: str
    description: str | None
    quantity: Decimal
    quantity_received: Decimal
    unit_price: Decimal
    tax_rate: Decimal
    line_total: Decimal

    @property
    def remaining(self) -> Decimal:
        return self.quantity - self.quantity_received


class PurchaseOrderOut(BaseModel):
    id: int
    code: str
    supplier_id: int
    supplier_code: str | None = None
    supplier_name: str | None = None
    site_id: int
    warehouse_id: int
    status: str
    reference: str | None
    notes: str | None
    subtotal: Decimal
    total_tax: Decimal
    total_amount: Decimal
    ordered_at: datetime | None
    sent_at: datetime | None
    expected_at: date | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    lines: list[PurchaseOrderLineOut] = []


class PurchaseOrderUpdateIn(BaseModel):
    """Édition d'un brouillon : tous les champs sont optionnels (PATCH)."""

    supplier_id: int | None = None
    warehouse_id: int | None = None
    lines: list[PurchaseOrderLineIn] | None = None
    reference: str | None = None
    notes: str | None = None
    expected_at: date | None = None


class PurchaseOrderTransitionIn(BaseModel):
    status: str
    reason: str | None = None


# ── Réceptions ────────────────────────────────────────────────────────────


class ReceiptLineIn(BaseModel):
    purchase_order_line_id: int
    quantity_received: Decimal = Field(..., gt=0)


class ReceiptCreateIn(BaseModel):
    lines: list[ReceiptLineIn] = Field(..., min_length=1)
    notes: str | None = None
    # Dépôt de réception ; par défaut celui du bon de commande.
    warehouse_id: int | None = None


class ReceiptLineOut(BaseModel):
    id: int
    product_id: int
    product_code: str
    quantity_expected: Decimal
    quantity_received: Decimal
    unit_cost: Decimal
    line_total: Decimal


class ReceiptOut(BaseModel):
    id: int
    code: str
    purchase_order_id: int
    supplier_id: int
    warehouse_id: int
    status: str
    total_quantity: Decimal
    total_amount: Decimal
    total_tax: Decimal
    received_at: datetime | None
    lines: list[ReceiptLineOut] = []


# ── Factures fournisseur ──────────────────────────────────────────────────


class InvoiceLineIn(BaseModel):
    product_id: int
    quantity: Decimal = Field(..., gt=0)
    unit_price: Decimal = Field(default=0, ge=0)
    tax_rate: Decimal = Field(default=0, ge=0, le=100)
    description: str | None = None


class InvoiceCreateIn(BaseModel):
    reference: str | None = None
    issue_date: date | None = None
    due_date: date | None = None
    notes: str | None = None
    lines: list[InvoiceLineIn] | None = None


class InvoiceOut(BaseModel):
    id: int
    code: str
    supplier_id: int
    supplier_code: str | None = None
    supplier_name: str | None = None
    purchase_receipt_id: int | None
    reference: str | None
    status: str
    issue_date: date | None
    due_date: date | None
    subtotal: Decimal
    total_tax: Decimal
    total_amount: Decimal
    paid_amount: Decimal
    remaining_amount: Decimal


class AllocationIn(BaseModel):
    invoice_id: int
    amount: Decimal = Field(..., gt=0)


class PaymentCreateIn(BaseModel):
    supplier_id: int
    amount: Decimal = Field(..., gt=0)
    reference: str | None = None
    payment_date: date | None = None
    payment_method_id: int | None = None
    notes: str | None = None
    allocations: list[AllocationIn] = Field(..., min_length=1)


class PaymentOut(BaseModel):
    id: int
    code: str
    supplier_id: int
    amount: Decimal
    payment_date: date
    reference: str | None
    allocations: list[AllocationIn] = []


# ── Retours fournisseurs ──────────────────────────────────────────────────


class SupplierReturnLineIn(BaseModel):
    product_id: int
    quantity: Decimal = Field(..., gt=0)
    unit_cost: Decimal | None = None


class SupplierReturnIn(BaseModel):
    supplier_id: int
    warehouse_id: int
    lines: list[SupplierReturnLineIn] = Field(..., min_length=1)
    reason: str | None = None
    purchase_receipt_id: int | None = None
    supplier_invoice_id: int | None = None


# ── Balance âgée / relevé ─────────────────────────────────────────────────


class AgingOut(BaseModel):
    as_of: date
    current: Decimal = 0
    bucket_1_30: Decimal = 0
    bucket_31_60: Decimal = 0
    bucket_61_90: Decimal = 0
    bucket_90_plus: Decimal = 0
    total: Decimal = 0
    suppliers: list[dict] = []


class AgingSupplierOut(BaseModel):
    supplier_id: int
    supplier_code: str | None = None
    supplier_name: str | None = None
    current: Decimal = 0
    bucket_1_30: Decimal = 0
    bucket_31_60: Decimal = 0
    bucket_61_90: Decimal = 0
    bucket_90_plus: Decimal = 0
    total: Decimal = 0
