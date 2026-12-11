"""Réinitialise le mot de passe d'un compte utilisateur (admin, hors API).

Utilisation (variables d'environnement obligatoires) :

    RESET_EMAIL=admin@caisse.local RESET_NEW_PASSWORD='mot-de-passe-fort' \\
        python scripts/reset_password.py

Options :
    RESET_DB_URL   URL de la base. Par défaut : DATABASE_URL de l'environnement
                   (dans le conteneur `api` c'est la base de dev). Indiquez-la
                   explicitement si vous voulez cibler une autre base.
    RESET_RELEASE_LOCK=1 (défaut) : remet is_locked=false, locked_until/locked_at=NULL
                   et failed_login_attempts=0, comme le fait la route
                   POST /auth/reset-password.

Le script ne crée pas d'utilisateur : il échoue (en listant les comptes existants)
si le compte n'existe pas. Il réinitialise le mot de passe, remet les tentatives à
zéro et lève le verrouillage sans jeton (usage administrateur en local).
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

# Rend `app` importable quand le script est lancé depuis la racine (/app).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.security import hash_password
from app.models.users import User


def _now() -> datetime:
    return datetime.now(UTC)


def _target_url() -> str:
    url = os.environ.get("RESET_DB_URL") or settings.migration_url
    if not url:
        print("❌ Aucune base indiquée : définissez DATABASE_URL (ou RESET_DB_URL).", file=sys.stderr)
        raise SystemExit(2)
    return url


def _db_name(url: str) -> str:
    return urlsplit(url).path.lstrip("/").split("?")[0]


async def _reset(email: str, new_password: str, release_lock: bool) -> int:
    url = _target_url()
    db_name = _db_name(url)
    if not db_name:
        print("❌ Impossible de déterminer le nom de la base cible.", file=sys.stderr)
        return 2
    print(f"Base cible : {db_name}")

    engine = create_async_engine(url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            user = (await session.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()
            if user is None:
                existing = (await session.execute(select(User.email).order_by(User.id))).scalars().all()
                print(f"❌ Aucun utilisateur avec l'e-mail {email!r}.", file=sys.stderr)
                print(f"   Comptes existants : {', '.join(existing) if existing else '(aucun)'}", file=sys.stderr)
                return 1

            values = {
                "hashed_password": hash_password(new_password),
                "password_changed_at": _now(),
                "must_change_password": False,
            }
            if release_lock:
                values.update(
                    {
                        "is_locked": False,
                        "locked_until": None,
                        "locked_at": None,
                        "failed_login_attempts": 0,
                    }
                )
            await session.execute(update(User).where(User.id == user.id).values(**values))
            await session.commit()

            fresh = (await session.execute(select(User).where(User.id == user.id))).scalar_one()
        print("✅ Mot de passe réinitialisé.")
        print(f"   email           : {fresh.email}")
        print(f"   is_active       : {fresh.is_active}")
        print(f"   is_superuser    : {fresh.is_superuser}")
        print(f"   is_locked       : {fresh.is_locked} (verrouillage {'levé' if release_lock else 'inchangé'})")
        print(f"   failed_attempts : {fresh.failed_login_attempts}")
        print(f"   last_login      : {fresh.last_login_at}")
        return 0
    finally:
        await engine.dispose()


def main() -> int:
    email = os.environ.get("RESET_EMAIL", "").strip()
    password = os.environ.get("RESET_NEW_PASSWORD", "")
    if not email:
        print("❌ RESET_EMAIL est obligatoire (e-mail du compte).", file=sys.stderr)
        return 2
    if len(password) < settings.password_min_length:
        print(
            f"❌ RESET_NEW_PASSWORD doit contenir au moins {settings.password_min_length} caractères.",
            file=sys.stderr,
        )
        return 2
    release_lock = os.environ.get("RESET_RELEASE_LOCK", "1") not in ("0", "false", "False")
    try:
        return asyncio.run(_reset(email, password, release_lock))
    except Exception as exc:  # message clé, sans trace noyée
        print(f"❌ Échec : {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
