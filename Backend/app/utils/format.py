"""Arrondi et formatage monétaire (Decimal uniquement, jamais de float)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")


def to_decimal(value: object | None) -> Decimal | None:
    """Convertit proprement (str/int/Decimal/float) en Decimal, None si vide."""
    if value is None or value == "":
        return None
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value).replace(" ", "").replace("\u00a0", "").replace(",", "."))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Montant invalide : {value!r}") from exc


def quantize_amount(value: object | None, decimals: int = 2) -> Decimal | None:
    """Arrondit un montant selon les décimales de la devise (demi vers le haut)."""
    amount = to_decimal(value)
    if amount is None:
        return None
    exponent = Decimal(1).scaleb(-int(decimals))
    return amount.quantize(exponent, rounding=ROUND_HALF_UP)


def format_money(
    value: object | None,
    symbol: str = "",
    decimals: int = 2,
    thousands_sep: str = " ",
    decimal_sep: str = ",",
) -> str:
    """Formate un montant pour l'affichage (étiquettes, PDF, exports)."""
    amount = quantize_amount(value, decimals)
    if amount is None:
        return "—"
    text = f"{amount:,.{decimals}f}"
    if thousands_sep:
        text = text.replace(",", thousands_sep)
    if decimal_sep != ".":
        text = text.replace(".", decimal_sep)
    return f"{text} {symbol}".strip()


def format_number(value: object | None, decimals: int = 2, decimal_sep: str = ",") -> str:
    amount = quantize_amount(value, decimals)
    if amount is None:
        return "—"
    return f"{amount:.{decimals}f}".replace(".", decimal_sep)


def format_currency(value: object | None, symbol: str, decimals: int = 2) -> str:
    return format_money(value, symbol=symbol, decimals=decimals)
