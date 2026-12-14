"""Schémas HTTP du module clients (création, PATCH partiel, paiements)."""

from __future__ import annotations

# Pydantic résout ces types à l'exécution : ne pas les déplacer sous TYPE_CHECKING.
from datetime import datetime  # noqa: TC003
from decimal import Decimal  # noqa: TC003
from uuid import UUID  # noqa: TC003

from pydantic import BaseModel, Field


class CustomerCreateIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=30)
    name: str = Field(..., min_length=1, max_length=200)
    type: str = Field(default="individual", pattern="^(individual|company|government)$")
    contact_name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=50)
    mobile: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=1000)
    city: str | None = Field(default=None, max_length=100)
    country: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    fiscal_id: str | None = Field(default=None, max_length=50)  # NIF
    rccm: str | None = Field(default=None, max_length=50)
    notes: str | None = Field(default=None, max_length=1000)
    tax_code_id: UUID | None = None
    tax_regime_id: UUID | None = None
    payment_method_id: int | None = None
    payment_terms: str | None = Field(default=None, max_length=50)
    payment_terms_days: int = Field(default=30, ge=0, le=365)
    credit_limit: Decimal | None = Field(default=None, ge=0)
    is_active: bool = True
    external_id: str | None = Field(default=None, max_length=50)
    sage_code: str | None = Field(default=None, max_length=50)
    sage_sync_status: str = Field(default="pending", max_length=30)


class CustomerUpdateIn(CustomerCreateIn):
    """PATCH partiel : seuls les champs envoyés sont modifiés."""

    code: str | None = Field(default=None, min_length=1, max_length=30)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    type: str | None = Field(default=None, pattern="^(individual|company|government)$")
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    credit_limit: Decimal | None = Field(default=None, ge=0)
    is_active: bool | None = None
    sage_sync_status: str | None = Field(default=None, max_length=30)


class CustomerAllocationIn(BaseModel):
    invoice_id: int
    amount: Decimal = Field(..., gt=0)


class CustomerPaymentIn(BaseModel):
    amount: Decimal = Field(..., gt=0)
    payment_method_id: int | None = None
    reference: str | None = Field(default=None, max_length=100)
    payment_date: datetime | None = None
    notes: str | None = Field(default=None, max_length=500)
    # Acompte explicite : le montant peut dépasser le restant dû, le surplus
    # est enregistré en dépôt client.
    is_deposit: bool = False
    allocations: list[CustomerAllocationIn] = []


class CreditCheckIn(BaseModel):
    amount: Decimal = Field(..., ge=0)


class CustomerReceivableIn(BaseModel):
    """Créance à crédit (écriture au journal, contrôlée sous verrou client)."""

    amount: Decimal = Field(..., gt=0)
    code: str | None = Field(default=None, max_length=30)
    due_date: datetime | None = None
    notes: str | None = Field(default=None, max_length=1000)
