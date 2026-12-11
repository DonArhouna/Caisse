"""Codes-barres EAN-13 internes : calcul du chiffre de contrôle et séquence atomique.

Un code interne est construit ainsi : `préfixe société (1-7 chiffres)` +
`compteur sur les chiffres restants` + `chiffre de contrôle calculé`.
Le compteur est incrémenté par un `UPDATE ... RETURNING` sur la ligne société :
PostgreSQL verrouille la ligne, donc deux créations simultanées obtiennent deux
numéros distincts (aucun doublon possible).
"""

from __future__ import annotations

import re

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.organization import Company

EAN13_PATTERN = re.compile(r"^\d{13}$")
BODY_LENGTH = 12


class BarcodeError(ValueError):
    """Code-barres invalide (format, chiffre de contrôle, séquence épuisée)."""


def ean13_check_digit(body: str) -> int:
    """Chiffre de contrôle EAN-13 (poids 1,3,1,3… depuis la gauche)."""
    if len(body) != BODY_LENGTH or not body.isdigit():
        raise BarcodeError("Le corps d'un EAN-13 doit comporter exactement 12 chiffres")
    total = sum(int(digit) * (1 if index % 2 == 0 else 3) for index, digit in enumerate(body))
    return (10 - total % 10) % 10


def with_check_digit(body: str) -> str:
    return f"{body}{ean13_check_digit(body)}"


def is_valid_ean13(code: str) -> bool:
    if not isinstance(code, str) or not EAN13_PATTERN.match(code):
        return False
    try:
        return ean13_check_digit(code[:BODY_LENGTH]) == int(code[-1])
    except BarcodeError:
        return False


def normalize_prefix(prefix: str | None) -> str:
    value = (prefix or settings.barcode_default_prefix).strip()
    digits = "".join(ch for ch in value if ch.isdigit())
    if not digits or len(digits) > 7:
        raise BarcodeError("Le préfixe EAN-13 doit comporter entre 1 et 7 chiffres")
    return digits


def build_body(prefix: str, sequence: int) -> str:
    prefix = normalize_prefix(prefix)
    if sequence <= 0:
        raise BarcodeError("La séquence de codes-barres doit être positive")
    width = BODY_LENGTH - len(prefix)
    text = str(sequence)
    if len(text) > width:
        raise BarcodeError("Séquence de codes-barres épuisée pour ce préfixe")
    return f"{prefix}{text.zfill(width)}"


def build_ean13(prefix: str, sequence: int) -> str:
    return with_check_digit(build_body(prefix, sequence))


async def next_ean13(session: AsyncSession, company_id: int) -> str:
    """Incrémente la séquence de la société et retourne le code EAN-13 associé."""
    result = await session.execute(
        update(Company)
        .where(Company.id == company_id)
        .values(barcode_sequence=Company.barcode_sequence + 1)
        .returning(Company.barcode_prefix, Company.barcode_sequence)
    )
    row = result.one_or_none()
    if row is None:
        raise BarcodeError("Société introuvable : impossible de générer un code-barres")
    prefix, sequence = row
    return build_ean13(prefix, int(sequence))


def validate_barcode(barcode: str) -> str:
    """Valide un code saisi : 8/12/13/14 chiffres ou code alphanumérique Code128.

    Un EAN-13 (13 chiffres) est vérifié par son chiffre de contrôle ; les codes
    alphanumériques restent acceptés (étiquettes internes, Code128).
    """
    value = barcode.strip()
    if not value:
        raise BarcodeError("Le code-barres est vide")
    if len(value) > 50:
        raise BarcodeError("Le code-barres ne peut pas dépasser 50 caractères")
    if value.isdigit():
        if len(value) == 13 and not is_valid_ean13(value):
            raise BarcodeError("Chiffre de contrôle EAN-13 invalide")
        if len(value) not in (8, 12, 13, 14):
            raise BarcodeError("Un code numérique doit comporter 8, 12, 13 ou 14 chiffres")
    elif not re.match(r"^[A-Za-z0-9\-_.]+$", value):
        raise BarcodeError("Le code-barres contient des caractères non autorisés")
    return value
