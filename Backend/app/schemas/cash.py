"""Schémas HTTP du module caisse (registres, sessions, mouvements, rapport Z)."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class CashRegisterCreateIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=20)
    site_id: int = Field(..., ge=1)
    name: str = Field(..., min_length=1, max_length=200)
    default_warehouse_id: int | None = None
    opening_balance: Decimal = Field(default=Decimal("0"), ge=0)
    receipt_printer_type: str = Field(default="browser", max_length=30)
    receipt_print_width_mm: int = Field(default=80, ge=40, le=120)
    logo_id: str | None = Field(default=None, max_length=50)
    settings: str | None = Field(default=None, max_length=4000)
    is_active: bool = True


class CashRegisterUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    default_warehouse_id: int | None = None
    opening_balance: Decimal | None = Field(default=None, ge=0)
    receipt_printer_type: str | None = Field(default=None, max_length=30)
    receipt_print_width_mm: int | None = Field(default=None, ge=40, le=120)
    logo_id: str | None = Field(default=None, max_length=50)
    settings: str | None = Field(default=None, max_length=4000)
    is_active: bool | None = None


class CashSessionOpenIn(BaseModel):
    cash_register_id: int = Field(..., ge=1)
    opening_balance: Decimal = Field(default=Decimal("0"), ge=0)
    notes: str | None = Field(default=None, max_length=1000)


class CashMovementIn(BaseModel):
    movement_type: Literal["in", "out"]
    amount: Decimal = Field(..., gt=0)
    reason: str = Field(..., min_length=1, max_length=500)


class CashSessionCloseIn(BaseModel):
    counted_balance: Decimal = Field(..., ge=0)
    comment: str | None = Field(default=None, max_length=1000)


class CashSessionOut(BaseModel):
    id: int
    code: str
    cash_register_id: int
    user_id: int
    company_id: int
    site_id: int
    status: str
    opening_balance: Decimal
    theoretical_cash: Decimal | None = None
    counted_cash: Decimal | None = None
    difference: Decimal | None = None
    comment: str | None = None
    opened_at: datetime
    closed_at: datetime | None = None
    closed_by_id: int | None = None
    currency_decimals: int = 2

    def model_post_init(self, __context: object) -> None:
        return None


class CashMovementOut(BaseModel):
    id: int
    session_id: int
    movement_type: str
    amount: Decimal
    reason: str
    user_id: int
    created_at: datetime


class CashZReportOut(BaseModel):
    id: int
    session_id: int
    number: str
    sequence: int
    company_id: int
    site_id: int
    cash_register_id: int
    cashier_id: int
    closed_by_id: int
    opened_at: datetime
    closed_at: datetime
    opening_balance: Decimal
    theoretical_cash: Decimal
    counted_cash: Decimal
    difference: Decimal
    payments_cash: Decimal
    payments_card: Decimal
    payments_mobile: Decimal
    payments_cheque: Decimal
    payments_credit: Decimal
    total_in: Decimal
    total_out: Decimal
    total_refund: Decimal
    comment: str | None
