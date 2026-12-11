"""Numérotation documentaire séquentielle, sans trou, par société et par site.

Une ligne `numbering_series` par (société, série) ; la série inclut le site dans
sa clé (`bc:3` pour les bons de commande du site 3). L'incrément utilise
`UPDATE ... RETURNING` : PostgreSQL verrouille la ligne, donc deux créations
simultanées obtiennent deux numéros distincts et consécutifs.

Aucun trou : un numéro n'est consommé qu'au moment de la création du document,
dans la même transaction. Un document annulé conserve son numéro.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.numbering import NumberingSeries


class NumberingError(RuntimeError):
    """Série de numérotation introuvable ou invalide."""


def series_key(kind: str, site_id: int | None) -> str:
    return f"{kind}:{site_id or 0}"


async def next_document_code(
    session: AsyncSession,
    *,
    company_id: int,
    site_id: int | None,
    kind: str,
    prefix: str,
    padding: int = 5,
) -> str:
    """Réserve le prochain numéro et retourne le code formaté (`BC-00001`)."""
    key = series_key(kind, site_id)

    # Création paresseuse de la série (idempotente : ON CONFLICT DO NOTHING).
    await session.execute(
        insert(NumberingSeries)
        .values(
            code=key,
            company_id=company_id,
            site_id=site_id,
            prefix=prefix,
            initial_value=1,
            current_value=1,
            step=1,
            padding=padding,
            is_active=True,
        )
        .on_conflict_do_nothing(
            index_elements=["company_id", "code"],
            index_where=NumberingSeries.deleted_at.is_(None),
        )
    )

    result = await session.execute(
        update(NumberingSeries)
        .where(
            NumberingSeries.company_id == company_id,
            NumberingSeries.code == key,
            NumberingSeries.deleted_at.is_(None),
        )
        .values(
            current_value=NumberingSeries.current_value + NumberingSeries.step,
            last_generated_at=datetime.now(UTC),
        )
        .returning(NumberingSeries.current_value, NumberingSeries.step, NumberingSeries.prefix, NumberingSeries.padding)
    )
    row = result.one_or_none()
    if row is None:
        raise NumberingError("Série de numérotation introuvable")

    current, step, stored_prefix, stored_padding = row
    # `current_value` vient d'être incrémenté : le numéro attribué est le précédent.
    number = int(current) - int(step or 1)
    return f"{(stored_prefix or prefix).strip()}-{number:0{int(stored_padding or padding)}d}"


async def current_series(session: AsyncSession, company_id: int, kind: str) -> list[NumberingSeries]:
    stmt = select(NumberingSeries).where(
        NumberingSeries.company_id == company_id,
        NumberingSeries.code.like(f"{kind}:%"),
        NumberingSeries.deleted_at.is_(None),
    )
    return list((await session.execute(stmt)).scalars().all())
